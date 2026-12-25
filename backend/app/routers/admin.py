"""Routes only the admin can use. A normal user gets 403, and someone not logged in gets 401."""
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_admin
from ..models import AccessRequest, PacketLog, PortPermission, SwitchPort, User
from ..responses import ApiError, ok
from ..schemas import RoleIn
from ..serializers import user_out

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users")
def list_users(_=Depends(require_admin), db: Session = Depends(get_db)):
    """Phone numbers are encrypted in the database. We decrypt them here for the admin."""
    return ok([user_out(u) for u in db.scalars(select(User).order_by(User.id))])


@router.patch("/users/{user_id}/role")
def set_role(user_id: int, body: RoleIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if target is None:
        raise ApiError(404, f"User {user_id} not found")
    if target.id == admin.id and body.role != "admin":
        raise ApiError(400, "You cannot remove your own admin role", "SELF_DEMOTION")
    target.role = body.role
    target.token_version += 1      # force a fresh login so the new role is in the token
    db.commit()
    return ok(user_out(target))


@router.get("/stats")
def stats(_=Depends(require_admin), db: Session = Depends(get_db)):
    count = lambda stmt: db.scalar(stmt) or 0
    return ok({
        "users": count(select(func.count(User.id))),
        "ports": count(select(func.count(SwitchPort.id))),
        "pending_requests": count(select(func.count(AccessRequest.id)).where(AccessRequest.status == "PENDING")),
        "active_permissions": count(select(func.count(PortPermission.id)).where(PortPermission.revoked_at.is_(None))),
        "packets_logged": count(select(func.count(PacketLog.id))),
        "packets_dropped": count(select(func.count(PacketLog.id)).where(PacketLog.action == "DROPPED")),
    })
