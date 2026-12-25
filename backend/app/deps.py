"""Login and role checks.

The middleware reads the JWT from the cookie on every request.
Then each protected route checks it: no valid token = 401, wrong role = 403.
"""
import hmac
import logging

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware

from .config import COOKIE_NAME, SWITCH_SHARED_SECRET
from .database import get_db
from .models import User
from .responses import ApiError
from .security import decode_access_token


access_log = logging.getLogger("vswitchgate.access")


class AccessLogMiddleware(BaseHTTPMiddleware):
    """Writes one log line per request, with the TCP client IP and the X-Real-IP header from Nginx."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        # server.py calls /switch every few seconds, that would fill the log
        if "/api/v1/switch/" not in request.url.path:
            access_log.info(
                "client=%s X-Real-IP=%s %s %s -> %s",
                request.client.host if request.client else "-",
                request.headers.get("x-real-ip", "-")[:45],
                request.method, request.url.path, response.status_code,
            )
        return response


class JWTCookieMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        token = request.cookies.get(COOKIE_NAME)
        request.state.claims = decode_access_token(token) if token else None
        return await call_next(request)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    claims = getattr(request.state, "claims", None)
    if not claims:
        raise ApiError(401, "Not logged in (missing, invalid or expired token)")
    user = db.get(User, int(claims["sub"]))
    # token_version goes up when the password changes, so old tokens stop working
    if user is None or user.token_version != claims.get("tv"):
        raise ApiError(401, "Session is no longer valid, please log in again")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise ApiError(403, "Admin role required")
    return user


def require_switch(x_switch_secret: str | None = Header(default=None)) -> None:
    """Only server.py knows SWITCH_SHARED_SECRET, so only it can call the /switch routes."""
    if not x_switch_secret or not hmac.compare_digest(x_switch_secret, SWITCH_SHARED_SECRET):
        raise ApiError(401, "Invalid switch credentials")


def can_manage_port(user: User, port) -> bool:
    return user.role == "admin" or port.owner_id == user.id
