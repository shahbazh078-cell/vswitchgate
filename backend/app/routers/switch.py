"""Routes used only by sockets/server.py.

They are protected with the X-Switch-Secret header instead of a login cookie.
server.py never connects to the database itself, it asks these routes instead.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from ..database import atomic, get_db
from ..deps import require_switch
from ..models import PacketLog, PortPermission, PortSession, SwitchPort, User, Vlan
from ..responses import ok
from ..schemas import SwitchAuthorizeIn, SwitchLogBatch, SwitchRouteCheckIn, SwitchStatusIn
from ..security import key_fingerprint

router = APIRouter(prefix="/switch", tags=["internal: switch data plane"], dependencies=[Depends(require_switch)])


def _deny(reason: str, **extra):
    return ok({"allowed": False, "reason": reason, **extra})


@router.get("/topology")
def topology(db: Session = Depends(get_db)):
    vlans = db.scalars(select(Vlan).order_by(Vlan.vlan_id)).all()
    ports = db.scalars(select(SwitchPort).order_by(SwitchPort.port_number)).all()
    return ok({
        "vlans": [
            {"vlan_id": v.vlan_id, "name": v.name, "subnet": v.subnet,
             "gateway_ip": v.gateway_ip, "routing_enabled": v.routing_enabled}
            for v in vlans
        ],
        "ports": [
            {"port_number": p.port_number, "mode": p.mode, "vlans": p.carried_vlans(),
             "gateway_enabled": p.gateway_enabled, "shutdown": p.shutdown, "owner_id": p.owner_id}
            for p in ports
        ],
    })


@router.post("/authorize")
def authorize(body: SwitchAuthorizeIn, db: Session = Depends(get_db)):
    """Checks if a port key is valid. server.py calls this when a host connects, and again every few seconds."""
    perm = db.scalar(select(PortPermission).where(
        PortPermission.key_hash == key_fingerprint(body.port_key),
        PortPermission.revoked_at.is_(None),
    ))
    if perm is None:
        return _deny("ERR_PORT_ACCESS_DENIED: unknown or revoked port key")
    port, user = perm.port, perm.user
    if port.shutdown:
        return _deny(f"ERR_PORT_SHUTDOWN: port {port.port_number} is shut down")
    if perm.permission_type != port.mode:
        return _deny(f"ERR_MODE_MISMATCH: key is for {perm.permission_type} but port is now {port.mode}")

    if port.mode == "ACCESS":
        vlans = [port.access_vlan_id]
    else:
        vlans = sorted(set(perm.vlans) & set(port.carried_vlans()))   # owner may have shrunk the trunk
        if not vlans:
            return _deny("ERR_VLAN_NOT_ALLOWED_ON_TRUNK: none of your granted VLANs are on this trunk now")

    return ok({
        "allowed": True,
        "permission_id": perm.id,
        "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role},
        "port": {"port_number": port.port_number, "name": port.name, "mode": port.mode},
        "vlans": vlans,
    })


@router.post("/route-check")
def route_check(body: SwitchRouteCheckIn, db: Session = Depends(get_db)):
    """Checks if this user may send traffic to another VLAN through this port's gateway."""
    src = db.get(Vlan, body.src_vlan)
    dst = db.get(Vlan, body.dst_vlan)
    port = db.scalar(select(SwitchPort).where(SwitchPort.port_number == body.dst_port_number))
    user = db.get(User, body.user_id)
    if not (src and dst and port and user):
        return _deny("ERR_NO_ROUTE: unknown VLAN, port or user")
    if not src.routing_enabled:
        return _deny(f"ERR_ROUTING_DISABLED: inter-VLAN routing is off for VLAN {src.vlan_id}")
    if not dst.routing_enabled:
        return _deny(f"ERR_ROUTING_DISABLED: inter-VLAN routing is off for VLAN {dst.vlan_id}")
    if port.shutdown or not port.gateway_enabled:
        return _deny(f"ERR_GATEWAY_DISABLED: gateway on port {port.port_number} is off")
    if body.dst_vlan not in port.carried_vlans():
        return _deny(f"ERR_NO_ROUTE: port {port.port_number} does not carry VLAN {body.dst_vlan}")

    if user.role == "admin":
        return ok({"allowed": True, "via": dst.gateway_ip, "basis": "admin"})
    if port.owner_id == user.id:
        return ok({"allowed": True, "via": dst.gateway_ip, "basis": "port owner"})
    grant = db.scalar(select(PortPermission).where(
        PortPermission.port_id == port.id,
        PortPermission.user_id == user.id,
        PortPermission.permission_type == "GATEWAY",
        PortPermission.revoked_at.is_(None),
        or_(func.cardinality(PortPermission.vlans) == 0, PortPermission.vlans.any(body.dst_vlan)),
    ))
    if grant is None:
        return _deny(f"ERR_NO_GATEWAY_PERMISSION: request GATEWAY access on port {port.port_number}")
    return ok({"allowed": True, "via": dst.gateway_ip, "basis": f"GATEWAY grant #{grant.id}"})


@router.post("/logs", status_code=201)
def write_logs(body: SwitchLogBatch, db: Session = Depends(get_db)):
    db.add_all(PacketLog(**e.model_dump()) for e in body.entries)
    db.commit()
    return ok({"stored": len(body.entries)}, 201)


@router.put("/status")
def update_status(body: SwitchStatusIn, db: Session = Depends(get_db)):
    """server.py sends the full list of plugged in hosts, and we replace the old list with it."""
    now = datetime.now(timezone.utc)
    with atomic(db):
        db.execute(delete(PortSession))
        db.add_all(PortSession(**s.model_dump(), last_seen=now) for s in body.sessions)
    return ok({"connected": len(body.sessions)})
