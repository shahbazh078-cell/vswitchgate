"""Public routes /health and /whoami."""
import socket

from fastapi import APIRouter, Request

from ..config import SERVER_IP, TRUSTED_PROXY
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
    # client_ip is the other end of the TCP connection. Behind Nginx that is VM1, not the laptop.
    client_ip = request.client.host if request.client else None
    x_real_ip = request.headers.get("x-real-ip")

    # Nginx puts the laptop's IP in X-Real-IP. Only use it if the request really came from Nginx.
    via_proxy = bool(TRUSTED_PROXY) and client_ip == TRUSTED_PROXY and bool(x_real_ip)
    real_client_ip = x_real_ip if via_proxy else client_ip

    return ok({
        "client_ip": client_ip,
        "client_port": request.client.port if request.client else None,
        "x_real_ip": x_real_ip,
        "x_forwarded_for": request.headers.get("x-forwarded-for"),
        "via_proxy": via_proxy,
        "real_client_ip": real_client_ip,
        "server_ip": SERVER_IP,
        "locality": "local" if real_client_ip in LOCAL_IPS else "remote",
    })
