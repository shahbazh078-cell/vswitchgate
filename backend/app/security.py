"""bcrypt passwords, HS256 JWTs, Fernet encryption at rest, port access keys."""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from .config import FERNET_KEY, JWT_ALGORITHM, JWT_EXPIRE_MINUTES, JWT_SECRET

_fernet = Fernet(FERNET_KEY.encode())


# ---------- passwords (bcrypt) ----------
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


# ---------- JWT (signed, NOT encrypted: anyone can base64-decode the claims) ----------
def create_access_token(user_id: int, role: str, token_version: int) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(user_id),
        "role": role,
        "tv": token_version,
        "iat": now,
        "exp": now + timedelta(minutes=JWT_EXPIRE_MINUTES),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(claims, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """Returns the claims, or None if the signature is wrong or the token has expired."""
    try:
        return jwt.decode(
            token, JWT_SECRET, algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "role", "exp", "iat"]},
        )
    except jwt.PyJWTError:
        return None


# ---------- Fernet (AES-128-CBC + HMAC-SHA256) ----------
def encrypt(value: str | None) -> str | None:
    if value is None:
        return None
    return _fernet.encrypt(value.encode()).decode()


def decrypt(token: str | None) -> str | None:
    if token is None:
        return None
    try:
        return _fernet.decrypt(token.encode()).decode()
    except InvalidToken:
        return None


# ---------- Port access keys ----------
def new_port_key() -> str:
    return "vsg_" + secrets.token_urlsafe(24)


def key_fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()
