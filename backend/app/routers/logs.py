"""Packet / attach logs written by server.py. Admin sees all; a user sees traffic of their hosts and ports."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import PacketLog, SwitchPort, User
from ..responses import ok
from ..serializers import log_out

router = APIRouter(prefix="/logs", tags=["logs"])


@router.get("")
def list_logs(
    limit: int = Query(100, ge=1, le=1000),
    action: str | None = Query(None, max_length=20),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(PacketLog).order_by(PacketLog.id.desc()).limit(limit)
    if action:
        stmt = stmt.where(PacketLog.action == action.upper())
    if user.role != "admin":
        my_ports = select(SwitchPort.port_number).where(SwitchPort.owner_id == user.id)
        stmt = stmt.where(or_(
            PacketLog.user_id == user.id,
            PacketLog.src_port.in_(my_ports),
            PacketLog.dst_port.in_(my_ports),
        ))
    return ok([log_out(l) for l in db.scalars(stmt)])
