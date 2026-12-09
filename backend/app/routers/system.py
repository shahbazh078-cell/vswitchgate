"""Public diagnostics: /health and /whoami (Phase 1 sections 3.1, 3.4, 3.5)."""
import socket

from fastapi import APIRouter, Request

from ..config import SERVER_IP
from ..database import database_is_reachable
from ..responses import ok

router = APIRouter(tags=["system"])

LOCAL_IPS = {"127.0.0.1", "::1", SERVER_IP}


@router.get("/health")
def health():
    return ok({
        "hostname": socket.gethostname(),
        "ip": SERVER_IP,              # from .env, not gethostbyname() (127.0.1.1 on Ubuntu)
        "database": database_is_reachable(),
    })


@router.get("/whoami")
def whoami(request: Request):
    client_ip = request.client.host if request.client else None
    return ok({
        "client_ip": client_ip,
        "client_port": request.client.port if request.client else None,
        "server_ip": SERVER_IP,
        "locality": "local" if client_ip in LOCAL_IPS else "remote",
    })
