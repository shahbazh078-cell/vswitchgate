"""Pydantic models that check the input. If the input is wrong, the API returns 400."""
import ipaddress
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

PHONE_RE = re.compile(r"^\+?[0-9]{10,15}$")


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _normalize_phone(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.replace(" ", "").replace("-", "")
    if not PHONE_RE.match(v):
        raise ValueError("phone must be 10-15 digits, optional leading +")
    return v


def _check_password(value: str) -> str:
    if len(value.encode()) > 72:
        raise ValueError("password must be at most 72 bytes (bcrypt limit)")
    if not (re.search(r"[A-Za-z]", value) and re.search(r"[0-9]", value)):
        raise ValueError("password must contain at least one letter and one digit")
    return value


# Auth
class RegisterIn(_In):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8)
    phone: str | None = Field(default=None, description="Stored encrypted with Fernet")

    _pw = field_validator("password")(_check_password)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()

    _ph = field_validator("phone")(_normalize_phone)


class LoginIn(_In):
    email: str = Field(min_length=3, max_length=255)   # plain string: never reveal "bad format" vs "no account"
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class ProfileUpdateIn(_In):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    phone: str | None = None

    _ph = field_validator("phone")(_normalize_phone)


class ChangePasswordIn(_In):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8)

    _pw = field_validator("new_password")(_check_password)


class RoleIn(_In):
    role: Literal["user", "admin"]


# VLANs
class VlanIn(_In):
    vlan_id: int = Field(ge=1, le=4094)
    name: str = Field(min_length=1, max_length=50)
    subnet: str = Field(description="IPv4 network, e.g. 10.10.10.0/24")
    gateway_ip: str = Field(description="Gateway (SVI) address inside the subnet, e.g. 10.10.10.1")
    routing_enabled: bool = True

    @model_validator(mode="after")
    def _check_addresses(self):
        try:
            net = ipaddress.IPv4Network(self.subnet, strict=True)
        except ValueError as e:
            raise ValueError(f"subnet is not a valid IPv4 network: {e}")
        if net.prefixlen > 29:
            raise ValueError("subnet must be /29 or larger")
        try:
            gw = ipaddress.IPv4Address(self.gateway_ip)
        except ValueError:
            raise ValueError("gateway_ip is not a valid IPv4 address")
        if gw not in net or gw in (net.network_address, net.broadcast_address):
            raise ValueError("gateway_ip must be a usable host address inside subnet")
        self.subnet = str(net)
        return self


class VlanPatch(_In):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    routing_enabled: bool | None = None


# Switch ports
class PortCreate(_In):
    port_number: int = Field(ge=1, le=48)
    name: str = Field(min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=500)
    owner_id: int | None = None
    mode: Literal["ACCESS", "TRUNK"] = "ACCESS"
    access_vlan_id: int | None = Field(default=None, ge=1, le=4094)
    allowed_vlans: list[int] = Field(default_factory=list, max_length=64)
    gateway_enabled: bool = True

    @model_validator(mode="after")
    def _mode_rules(self):
        if self.mode == "ACCESS":
            if self.access_vlan_id is None:
                raise ValueError("ACCESS ports need access_vlan_id")
            self.allowed_vlans = []
        else:
            if not self.allowed_vlans:
                raise ValueError("TRUNK ports need a non-empty allowed_vlans list")
            self.allowed_vlans = sorted(set(self.allowed_vlans))
            self.access_vlan_id = None
        return self


class PortPatch(_In):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=500)
    owner_id: int | None = Field(default=None, description="Admin only")
    mode: Literal["ACCESS", "TRUNK"] | None = None
    access_vlan_id: int | None = Field(default=None, ge=1, le=4094)
    allowed_vlans: list[int] | None = Field(default=None, max_length=64)
    gateway_enabled: bool | None = None
    shutdown: bool | None = None


# Access requests
class AccessRequestIn(_In):
    port_id: int = Field(ge=1)
    request_type: Literal["ACCESS", "TRUNK", "GATEWAY"]
    requested_vlans: list[int] = Field(default_factory=list, max_length=64)
    reason: str = Field(min_length=5, max_length=500)

    @model_validator(mode="after")
    def _vlans(self):
        if any(not 1 <= v <= 4094 for v in self.requested_vlans):
            raise ValueError("VLAN ids must be between 1 and 4094")
        self.requested_vlans = sorted(set(self.requested_vlans))
        if self.request_type == "TRUNK" and not self.requested_vlans:
            raise ValueError("TRUNK requests must list requested_vlans")
        if self.request_type == "ACCESS" and self.requested_vlans:
            raise ValueError("ACCESS requests take no requested_vlans (an access port has exactly one VLAN)")
        return self


class DecisionIn(_In):
    note: str | None = Field(default=None, max_length=500)


# Internal: server.py -> API
class SwitchAuthorizeIn(_In):
    port_key: str = Field(min_length=10, max_length=100)


class SwitchRouteCheckIn(_In):
    user_id: int
    src_vlan: int = Field(ge=1, le=4094)
    dst_vlan: int = Field(ge=1, le=4094)
    dst_port_number: int = Field(ge=1, le=48)


class SwitchLogEntry(_In):
    action: str = Field(max_length=20)
    reason: str | None = Field(default=None, max_length=200)
    user_id: int | None = None
    client_addr: str | None = Field(default=None, max_length=64)
    locality: Literal["LOCAL", "REMOTE"] | None = None
    src_port: int | None = None
    dst_port: int | None = None
    src_vlan: int | None = None
    dst_vlan: int | None = None
    src_mac: str | None = Field(default=None, max_length=17)
    dst_mac: str | None = Field(default=None, max_length=17)
    src_ip: str | None = Field(default=None, max_length=45)
    dst_ip: str | None = Field(default=None, max_length=45)
    payload_bytes: int | None = None


class SwitchLogBatch(_In):
    entries: list[SwitchLogEntry] = Field(min_length=1, max_length=500)


class SwitchSession(_In):
    port_number: int = Field(ge=1, le=48)
    user_id: int
    client_addr: str = Field(max_length=64)
    locality: Literal["LOCAL", "REMOTE"]
    mac: str = Field(max_length=17)


class SwitchStatusIn(_In):
    sessions: list[SwitchSession] = Field(max_length=48)
