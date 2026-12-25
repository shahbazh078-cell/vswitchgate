"""Switch port routes.

GET     any logged in user
POST    admin only
PATCH   port owner or admin (only admin can change the owner)
DELETE  admin only
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import can_manage_port, get_current_user, require_admin
from ..models import PortPermission, PortSession, SwitchPort, User, Vlan
from ..responses import ApiError, ok
from ..schemas import PortCreate, PortPatch
from ..serializers import permission_out, port_out

router = APIRouter(prefix="/ports", tags=["ports"])


def get_port(db: Session, port_id: int) -> SwitchPort:
    port = db.get(SwitchPort, port_id)
    if port is None:
        raise ApiError(404, f"Port {port_id} not found")
    return port


def _vlans(db: Session, ids: list[int]) -> list[Vlan]:
    found = list(db.scalars(select(Vlan).where(Vlan.vlan_id.in_(ids))))
    missing = sorted(set(ids) - {v.vlan_id for v in found})
    if missing:
        raise ApiError(400, f"Unknown VLAN(s): {missing}", "UNKNOWN_VLAN")
    return found


def _owner(db: Session, owner_id: int | None) -> int | None:
    if owner_id is not None and db.get(User, owner_id) is None:
        raise ApiError(400, f"User {owner_id} does not exist", "UNKNOWN_USER")
    return owner_id


@router.get("")
def list_ports(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ports = db.scalars(select(SwitchPort).order_by(SwitchPort.port_number)).all()
    mine = db.scalars(
        select(PortPermission).where(PortPermission.user_id == user.id, PortPermission.revoked_at.is_(None))
    ).all()
    grants: dict[int, list[str]] = {}
    for perm in mine:
        grants.setdefault(perm.port_id, []).append(perm.permission_type)
    # server.py reports every 5 seconds. If it has been quiet for 15, it is not running any more.
    fresh = datetime.now(timezone.utc) - timedelta(seconds=15)
    live = {s.port_number: s for s in db.scalars(select(PortSession).where(PortSession.last_seen > fresh))}
    out = []
    for p in ports:
        item = port_out(p)
        host = live.get(p.port_number)
        item["connected"] = None if host is None else {
            "user": host.user.name if host.user else None, "mac": host.mac,
            "locality": host.locality, "client_addr": host.client_addr,
        }
        item["my_grants"] = grants.get(p.id, [])
        item["i_own_it"] = p.owner_id == user.id
        out.append(item)
    return ok(out)


@router.get("/{port_id}")
def read_port(port_id: int, _=Depends(get_current_user), db: Session = Depends(get_db)):
    return ok(port_out(get_port(db, port_id)))


@router.post("", status_code=201)
def create_port(body: PortCreate, _=Depends(require_admin), db: Session = Depends(get_db)):
    if db.scalar(select(SwitchPort).where(SwitchPort.port_number == body.port_number)):
        raise ApiError(400, f"Port number {body.port_number} already exists", "CONFLICT")
    if body.mode == "ACCESS":
        _vlans(db, [body.access_vlan_id])
    port = SwitchPort(
        port_number=body.port_number, name=body.name, description=body.description,
        owner_id=_owner(db, body.owner_id), mode=body.mode, access_vlan_id=body.access_vlan_id,
        gateway_enabled=body.gateway_enabled,
    )
    port.allowed_vlans = _vlans(db, body.allowed_vlans) if body.mode == "TRUNK" else []
    db.add(port)
    db.commit()
    return ok(port_out(port), 201)


@router.patch("/{port_id}")
def update_port(port_id: int, body: PortPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    port = get_port(db, port_id)
    if not can_manage_port(user, port):
        raise ApiError(403, "Only this port's owner or an admin can change it")
    changes = body.model_dump(exclude_unset=True)

    if "owner_id" in changes:
        if user.role != "admin":
            raise ApiError(403, "Only an admin can reassign port ownership")
        port.owner_id = _owner(db, changes["owner_id"])

    for field in ("name", "description", "gateway_enabled", "shutdown"):
        if field in changes and changes[field] is not None:
            setattr(port, field, changes[field])

    new_mode = changes.get("mode") or port.mode
    if new_mode == "ACCESS":
        vlan_id = changes.get("access_vlan_id") or port.access_vlan_id
        if vlan_id is None:
            raise ApiError(400, "ACCESS mode needs access_vlan_id", "VALIDATION_ERROR")
        _vlans(db, [vlan_id])
        port.mode, port.access_vlan_id, port.allowed_vlans = "ACCESS", vlan_id, []
    else:
        ids = changes.get("allowed_vlans")
        if ids is None:
            ids = [v.vlan_id for v in port.allowed_vlans]
        if not ids:
            raise ApiError(400, "TRUNK mode needs a non-empty allowed_vlans list", "VALIDATION_ERROR")
        port.mode, port.access_vlan_id = "TRUNK", None
        port.allowed_vlans = _vlans(db, sorted(set(ids)))

    db.commit()
    return ok(port_out(port))


@router.delete("/{port_id}")
def delete_port(port_id: int, _=Depends(require_admin), db: Session = Depends(get_db)):
    port = get_port(db, port_id)
    db.delete(port)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(400, "Port could not be deleted", "CONFLICT")
    return ok({"message": f"Port {port.port_number} deleted"})


@router.get("/{port_id}/acl")
def port_acl(port_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Shows who has access to this port (owner or admin only)."""
    port = get_port(db, port_id)
    if not can_manage_port(user, port):
        raise ApiError(403, "Only this port's owner or an admin can view its ACL")
    perms = db.scalars(
        select(PortPermission)
        .where(PortPermission.port_id == port.id, PortPermission.revoked_at.is_(None))
        .order_by(PortPermission.id)
    )
    return ok([permission_out(p) for p in perms])
