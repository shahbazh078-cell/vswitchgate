"""Turns database rows into JSON. Encrypted fields are decrypted here, only for users allowed to see them."""
from .models import AccessRequest, PacketLog, PortPermission, SwitchPort, User, Vlan
from .security import decrypt


def user_out(u: User, include_phone: bool = True) -> dict:
    data = {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "created_at": u.created_at}
    if include_phone:
        data["phone"] = decrypt(u.phone_encrypted)
    return data


def user_brief(u: User | None) -> dict | None:
    return None if u is None else {"id": u.id, "name": u.name, "email": u.email}


def vlan_out(v: Vlan) -> dict:
    return {
        "vlan_id": v.vlan_id, "name": v.name, "subnet": v.subnet,
        "gateway_ip": v.gateway_ip, "routing_enabled": v.routing_enabled,
    }


def port_out(p: SwitchPort) -> dict:
    gateways = []
    if p.mode == "ACCESS" and p.access_vlan is not None:
        gateways = [{"vlan_id": p.access_vlan.vlan_id, "gateway_ip": p.access_vlan.gateway_ip}]
    elif p.mode == "TRUNK":
        gateways = [{"vlan_id": v.vlan_id, "gateway_ip": v.gateway_ip} for v in p.allowed_vlans]
    return {
        "id": p.id,
        "port_number": p.port_number,
        "name": p.name,
        "description": p.description,
        "owner": user_brief(p.owner),
        "mode": p.mode,
        "access_vlan_id": p.access_vlan_id,
        "allowed_vlans": [v.vlan_id for v in p.allowed_vlans] if p.mode == "TRUNK" else [],
        "gateway_enabled": p.gateway_enabled,
        "gateways": gateways,
        "shutdown": p.shutdown,
        "updated_at": p.updated_at,
    }


def request_out(r: AccessRequest) -> dict:
    return {
        "id": r.id,
        "requester": user_brief(r.requester),
        "port": {"id": r.port.id, "port_number": r.port.port_number, "name": r.port.name} if r.port else None,
        "request_type": r.request_type,
        "requested_vlans": r.requested_vlans,
        "reason": r.reason,
        "status": r.status,
        "decided_by": user_brief(r.decided_by),
        "decision_note": r.decision_note,
        "created_at": r.created_at,
        "decided_at": r.decided_at,
    }


def permission_out(p: PortPermission) -> dict:
    """The key itself is never sent here. Use GET /permissions/{id}/key for that."""
    return {
        "id": p.id,
        "port": {"id": p.port.id, "port_number": p.port.port_number, "name": p.port.name, "mode": p.port.mode},
        "user": user_brief(p.user),
        "permission_type": p.permission_type,
        "vlans": p.vlans,
        "has_key": p.key_encrypted is not None,
        "request_id": p.request_id,
        "created_at": p.created_at,
        "revoked_at": p.revoked_at,
    }


def log_out(l: PacketLog) -> dict:
    return {c: getattr(l, c) for c in (
        "id", "created_at", "action", "reason", "user_id", "client_addr", "locality",
        "src_port", "dst_port", "src_vlan", "dst_vlan", "src_mac", "dst_mac", "src_ip", "dst_ip",
        "payload_bytes",
    )}
