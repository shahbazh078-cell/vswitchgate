"""PostgreSQL schema (SQLAlchemy ORM).

users                 accounts; password = bcrypt hash, phone = Fernet ciphertext
vlans                 VLAN id, subnet and its gateway (SVI) address
switch_ports          virtual switch ports: owner, ACCESS/TRUNK mode, access VLAN, gateway on/off
port_allowed_vlans    which VLANs a TRUNK port may carry (many-to-many)
access_requests       "please let me use your port / trunk / gateway"
port_permissions      the ACL: approved grants + Fernet-encrypted port access keys
packet_logs           every attach / forward / route / drop decision made by server.py
"""
from datetime import datetime

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index,
    Integer, String, Table, Text, func, text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

ROLES = ("user", "admin")
PORT_MODES = ("ACCESS", "TRUNK")
REQUEST_TYPES = ("ACCESS", "TRUNK", "GATEWAY")
REQUEST_STATUSES = ("PENDING", "APPROVED", "REJECTED", "CANCELLED")


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint(_in("role", ROLES), name="ck_users_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    phone_encrypted: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(10), default="user", server_default="user")
    # bumped on password change so every older JWT stops working
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    owned_ports: Mapped[list["SwitchPort"]] = relationship(back_populates="owner")


class Vlan(Base):
    __tablename__ = "vlans"
    __table_args__ = (CheckConstraint("vlan_id BETWEEN 1 AND 4094", name="ck_vlans_range"),)

    vlan_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(50))
    subnet: Mapped[str] = mapped_column(String(43), unique=True)       # e.g. 10.10.10.0/24
    gateway_ip: Mapped[str] = mapped_column(String(45))                # e.g. 10.10.10.1
    routing_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


port_allowed_vlans = Table(
    "port_allowed_vlans",
    Base.metadata,
    Column("port_id", ForeignKey("switch_ports.id", ondelete="CASCADE"), primary_key=True),
    Column("vlan_id", ForeignKey("vlans.vlan_id", ondelete="RESTRICT"), primary_key=True),
)


class SwitchPort(Base):
    __tablename__ = "switch_ports"
    __table_args__ = (
        CheckConstraint("port_number BETWEEN 1 AND 48", name="ck_ports_number"),
        CheckConstraint(_in("mode", PORT_MODES), name="ck_ports_mode"),
        CheckConstraint("mode <> 'ACCESS' OR access_vlan_id IS NOT NULL", name="ck_ports_access_has_vlan"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    port_number: Mapped[int] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    mode: Mapped[str] = mapped_column(String(6), default="ACCESS")
    access_vlan_id: Mapped[int | None] = mapped_column(ForeignKey("vlans.vlan_id", ondelete="RESTRICT"))
    gateway_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    shutdown: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    owner: Mapped[User | None] = relationship(back_populates="owned_ports")
    access_vlan: Mapped[Vlan | None] = relationship()
    allowed_vlans: Mapped[list[Vlan]] = relationship(secondary=port_allowed_vlans, order_by=Vlan.vlan_id)

    def carried_vlans(self) -> list[int]:
        if self.mode == "ACCESS":
            return [self.access_vlan_id] if self.access_vlan_id else []
        return [v.vlan_id for v in self.allowed_vlans]


class AccessRequest(Base):
    __tablename__ = "access_requests"
    __table_args__ = (
        CheckConstraint(_in("request_type", REQUEST_TYPES), name="ck_req_type"),
        CheckConstraint(_in("status", REQUEST_STATUSES), name="ck_req_status"),
        # A user may have only one PENDING request of each type per port.
        Index(
            "uq_req_one_pending", "requester_id", "port_id", "request_type",
            unique=True, postgresql_where=text("status = 'PENDING'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    port_id: Mapped[int] = mapped_column(ForeignKey("switch_ports.id", ondelete="CASCADE"), index=True)
    request_type: Mapped[str] = mapped_column(String(7))
    requested_vlans: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list, server_default="{}")
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(9), default="PENDING", server_default="PENDING")
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decision_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    requester: Mapped[User] = relationship(foreign_keys=[requester_id])
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_id])
    port: Mapped[SwitchPort] = relationship()


class PortPermission(Base):
    """One row of the port ACL. ACCESS/TRUNK grants carry a port access key; GATEWAY grants do not."""
    __tablename__ = "port_permissions"
    __table_args__ = (
        CheckConstraint(_in("permission_type", REQUEST_TYPES), name="ck_perm_type"),
        Index(
            "uq_perm_one_active", "port_id", "user_id", "permission_type",
            unique=True, postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    port_id: Mapped[int] = mapped_column(ForeignKey("switch_ports.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    permission_type: Mapped[str] = mapped_column(String(7))
    vlans: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list, server_default="{}")
    # Fernet ciphertext of the key (shown only to the key holder) ...
    key_encrypted: Mapped[str | None] = mapped_column(Text)
    # ... and SHA-256 of the key, so server.py can look a presented key up.
    # (Fernet output is randomised, so you cannot search by ciphertext.)
    key_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("access_requests.id", ondelete="SET NULL"))
    granted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    port: Mapped[SwitchPort] = relationship()
    user: Mapped[User] = relationship(foreign_keys=[user_id])


class PacketLog(Base):
    """Written by server.py through the internal API. Port numbers are copied (not FKs) so logs outlive ports."""
    __tablename__ = "packet_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    action: Mapped[str] = mapped_column(String(20), index=True)
    reason: Mapped[str | None] = mapped_column(String(200))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    client_addr: Mapped[str | None] = mapped_column(String(64))   # TCP ip:port of the host
    locality: Mapped[str | None] = mapped_column(String(6))       # LOCAL / REMOTE
    src_port: Mapped[int | None] = mapped_column(Integer)
    dst_port: Mapped[int | None] = mapped_column(Integer)
    src_vlan: Mapped[int | None] = mapped_column(Integer)
    dst_vlan: Mapped[int | None] = mapped_column(Integer)
    src_mac: Mapped[str | None] = mapped_column(String(17))
    dst_mac: Mapped[str | None] = mapped_column(String(17))
    src_ip: Mapped[str | None] = mapped_column(String(45))
    dst_ip: Mapped[str | None] = mapped_column(String(45))
    payload_bytes: Mapped[int | None] = mapped_column(Integer)
