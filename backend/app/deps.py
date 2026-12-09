"""Auth middleware + role checks.

The middleware runs on EVERY request: it reads the JWT from the HttpOnly cookie, verifies
signature + expiry, and stores the claims on request.state. Route dependencies then decide:
  no valid token           -> 401 NOT_AUTHENTICATED
  valid token, wrong role  -> 403 FORBIDDEN
"""
import hmac

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware

from .config import COOKIE_NAME, SWITCH_SHARED_SECRET
from .database import get_db
from .models import User
from .responses import ApiError
from .security import decode_access_token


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
    # token_version changes on password change -> old tokens die immediately
    if user is None or user.token_version != claims.get("tv"):
        raise ApiError(401, "Session is no longer valid, please log in again")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise ApiError(403, "Admin role required")
    return user


def require_switch(x_switch_secret: str | None = Header(default=None)) -> None:
    """Only server.py (which knows SWITCH_SHARED_SECRET) may call the /switch/* routes."""
    if not x_switch_secret or not hmac.compare_digest(x_switch_secret, SWITCH_SHARED_SECRET):
        raise ApiError(401, "Invalid switch credentials")


def can_manage_port(user: User, port) -> bool:
    return user.role == "admin" or port.owner_id == user.id
