"""The port ACL from the grantee's side: list my grants, reveal my key, rotate it, revoke."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import atomic, get_db
from ..deps import can_manage_port, get_current_user
from ..models import PortPermission, User
from ..responses import ApiError, ok
from ..security import decrypt, encrypt, key_fingerprint, new_port_key
from ..serializers import permission_out

router = APIRouter(prefix="/permissions", tags=["permissions"])


def _load(db: Session, perm_id: int, lock: bool = False) -> PortPermission:
    stmt = select(PortPermission).where(PortPermission.id == perm_id)
    if lock:
        stmt = stmt.with_for_update()
    perm = db.scalar(stmt)
    if perm is None:
        raise ApiError(404, f"Permission {perm_id} not found")
    return perm


@router.get("")
def list_permissions(
    include_revoked: bool = Query(False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(PortPermission).where(PortPermission.user_id == user.id).order_by(PortPermission.id)
    if not include_revoked:
        stmt = stmt.where(PortPermission.revoked_at.is_(None))
    return ok([permission_out(p) for p in db.scalars(stmt)])


@router.get("/{perm_id}/key")
def reveal_key(perm_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Decrypts the port access key. ONLY the key holder may do this - not the owner, not the admin."""
    perm = _load(db, perm_id)
    if perm.user_id != user.id:
        raise ApiError(403, "Only the key holder can view this key")
    if perm.revoked_at is not None:
        raise ApiError(400, "This permission has been revoked", "REVOKED")
    if perm.key_encrypted is None:
        raise ApiError(400, "GATEWAY permissions have no key; they apply to your attached hosts", "NO_KEY")
    return ok({
        "permission_id": perm.id,
        "port_number": perm.port.port_number,
        "mode": perm.permission_type,
        "vlans": perm.vlans,
        "port_key": decrypt(perm.key_encrypted),
        "usage": f"python client.py <SERVER_LAN_IP> --attach {decrypt(perm.key_encrypted)}",
    })


@router.post("/{perm_id}/rotate-key")
def rotate_key(perm_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Old key stops working at once (any session using it is kicked by server.py's re-check)."""
    with atomic(db):
        perm = _load(db, perm_id, lock=True)
        if perm.user_id != user.id and not can_manage_port(user, perm.port):
            raise ApiError(403, "Only the key holder, port owner or admin can rotate this key")
        if perm.revoked_at is not None or perm.key_encrypted is None:
            raise ApiError(400, "Nothing to rotate", "NO_KEY")
        key = new_port_key()
        perm.key_encrypted = encrypt(key)
        perm.key_hash = key_fingerprint(key)
    return ok(permission_out(perm))


@router.delete("/{perm_id}")
def revoke(perm_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    with atomic(db):
        perm = _load(db, perm_id, lock=True)
        if perm.user_id != user.id and not can_manage_port(user, perm.port):
            raise ApiError(403, "Only the port owner, an admin, or the holder can revoke this")
        if perm.revoked_at is not None:
            raise ApiError(400, "Already revoked", "REVOKED")
        perm.revoked_at = datetime.now(timezone.utc)
        perm.revoked_by_id = user.id
        perm.key_hash = None          # the key can never be looked up again
    return ok(permission_out(perm))
