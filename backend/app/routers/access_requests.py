"""Access requests: a user asks to use a port, and the owner or admin approves or rejects it.

Approving is done in one transaction:
  1. lock the request row, so two people can't approve it at the same time
  2. check that the request still fits the port
  3. save the permission with a new encrypted port key
  4. mark the request as APPROVED
If any step fails, nothing is saved.
"""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import atomic, get_db
from ..deps import can_manage_port, get_current_user
from ..models import AccessRequest, PortPermission, SwitchPort, User
from ..responses import ApiError, ok
from ..schemas import AccessRequestIn, DecisionIn
from ..security import encrypt, key_fingerprint, new_port_key
from ..serializers import permission_out, request_out

router = APIRouter(prefix="/access-requests", tags=["access requests"])


def check_against_port(request_type: str, vlans: list[int], port: SwitchPort) -> list[int]:
    """Checks that the request fits the port's current settings (400 if not).
    Returns the VLANs to give."""
    if port.shutdown:
        raise ApiError(400, f"Port {port.port_number} is administratively shut down", "PORT_SHUTDOWN")
    if request_type in ("ACCESS", "TRUNK") and port.mode != request_type:
        raise ApiError(
            400, f"Port {port.port_number} is in {port.mode} mode, not {request_type}", "MODE_MISMATCH"
        )
    if request_type == "ACCESS":
        return [port.access_vlan_id]
    carried = set(port.carried_vlans())
    extra = sorted(set(vlans) - carried)
    if extra:
        code = "VLAN_NOT_ALLOWED_ON_TRUNK" if request_type == "TRUNK" else "VLAN_NOT_ON_PORT"
        raise ApiError(400, f"VLAN(s) {extra} are not carried by port {port.port_number}", code)
    if request_type == "GATEWAY" and not port.gateway_enabled:
        raise ApiError(400, f"Gateway on port {port.port_number} is disabled", "GATEWAY_DISABLED")
    return sorted(vlans)   # for GATEWAY an empty list means "every VLAN on this port"


def _issue_grant(db: Session, req: AccessRequest, port: SwitchPort, decided_by: User, note: str | None):
    """Saves the permission and port key and marks the request approved.
    Must be called inside a transaction."""
    grant_vlans = check_against_port(req.request_type, req.requested_vlans, port)

    already = db.scalar(select(PortPermission).where(
        PortPermission.port_id == port.id, PortPermission.user_id == req.requester_id,
        PortPermission.permission_type == req.request_type, PortPermission.revoked_at.is_(None),
    ))
    if already:
        raise ApiError(400, "Requester already holds this permission", "ALREADY_GRANTED")

    perm = PortPermission(
        port_id=port.id, user_id=req.requester_id, permission_type=req.request_type,
        vlans=grant_vlans, granted_by_id=decided_by.id, request_id=req.id,
    )
    if req.request_type in ("ACCESS", "TRUNK"):
        key = new_port_key()
        perm.key_encrypted = encrypt(key)
        perm.key_hash = key_fingerprint(key)
    db.add(perm)

    req.status = "APPROVED"
    req.decided_by_id = decided_by.id
    req.decided_at = datetime.now(timezone.utc)
    req.decision_note = note
    db.flush()                  # send the INSERT/UPDATE now (still uncommitted) so errors surface here
    return perm


def _load(db: Session, request_id: int, lock: bool = False) -> AccessRequest:
    stmt = select(AccessRequest).where(AccessRequest.id == request_id)
    if lock:
        stmt = stmt.with_for_update()
    req = db.scalar(stmt)
    if req is None:
        raise ApiError(404, f"Access request {request_id} not found")
    return req


@router.post("", status_code=201)
def create_request(body: AccessRequestIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    port = db.get(SwitchPort, body.port_id)
    if port is None:
        raise ApiError(404, f"Port {body.port_id} not found")
    check_against_port(body.request_type, body.requested_vlans, port)   # fail fast with a clear 400

    req = AccessRequest(
        requester_id=user.id, port_id=port.id, request_type=body.request_type,
        requested_vlans=body.requested_vlans, reason=body.reason,
    )
    try:
        with atomic(db):
            db.add(req)
            db.flush()
            permission = None
            # If you own the port (or you are admin), no approval is needed, so approve it now
            if can_manage_port(user, port):
                permission = _issue_grant(db, req, port, user, "auto-approved: requester manages this port")
    except IntegrityError:
        raise ApiError(400, "You already have a pending request of this type for this port", "DUPLICATE_REQUEST")

    data = request_out(req)
    data["permission"] = permission_out(permission) if permission else None
    return ok(data, 201)


@router.get("")
def list_requests(
    box: Literal["mine", "inbox", "all"] = Query("mine", description="mine = I asked; inbox = for ports I own; all = admin"),
    status: Literal["PENDING", "APPROVED", "REJECTED", "CANCELLED"] | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(AccessRequest).join(SwitchPort).order_by(AccessRequest.id.desc())
    if box == "mine":
        stmt = stmt.where(AccessRequest.requester_id == user.id)
    elif box == "inbox":
        if user.role != "admin":
            stmt = stmt.where(SwitchPort.owner_id == user.id)
    elif user.role != "admin":
        raise ApiError(403, "Only an admin can list all requests")
    if status:
        stmt = stmt.where(AccessRequest.status == status)
    return ok([request_out(r) for r in db.scalars(stmt)])


@router.get("/{request_id}")
def read_request(request_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    req = _load(db, request_id)
    if req.requester_id != user.id and not can_manage_port(user, req.port):
        raise ApiError(403, "Not your request and not your port")
    return ok(request_out(req))


@router.post("/{request_id}/approve")
def approve(request_id: int, body: DecisionIn | None = None, user: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    with atomic(db):
        req = _load(db, request_id, lock=True)            # row lock until COMMIT/ROLLBACK
        if not can_manage_port(user, req.port):
            raise ApiError(403, "Only this port's owner or an admin can approve")
        if req.status != "PENDING":
            raise ApiError(400, f"Request is already {req.status}", "NOT_PENDING")
        port = db.scalar(select(SwitchPort).where(SwitchPort.id == req.port_id).with_for_update())
        permission = _issue_grant(db, req, port, user, body.note if body else None)

    data = request_out(req)
    data["permission"] = permission_out(permission)
    return ok(data)


@router.post("/{request_id}/reject")
def reject(request_id: int, body: DecisionIn | None = None, user: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    with atomic(db):
        req = _load(db, request_id, lock=True)
        if not can_manage_port(user, req.port):
            raise ApiError(403, "Only this port's owner or an admin can reject")
        if req.status != "PENDING":
            raise ApiError(400, f"Request is already {req.status}", "NOT_PENDING")
        req.status = "REJECTED"
        req.decided_by_id = user.id
        req.decided_at = datetime.now(timezone.utc)
        req.decision_note = body.note if body else None
    return ok(request_out(req))


@router.delete("/{request_id}")
def cancel(request_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    with atomic(db):
        req = _load(db, request_id, lock=True)
        if req.requester_id != user.id:
            raise ApiError(403, "Only the requester can cancel a request")
        if req.status != "PENDING":
            raise ApiError(400, f"Request is already {req.status}", "NOT_PENDING")
        req.status = "CANCELLED"
        req.decided_at = datetime.now(timezone.utc)
    return ok(request_out(req))
