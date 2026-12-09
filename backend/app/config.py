"""Settings loaded from .env with python-dotenv. Nothing secret lives in code."""
import os
from pathlib import Path

from dotenv import load_dotenv

# .env sits at the repo root (one level above backend/)
ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")


def _required(name: str) -> str:
    value = os.getenv(name)
    if not value or value.startswith("CHANGE_ME"):
        raise RuntimeError(f"{name} is missing from .env (see .env.example)")
    return value


DATABASE_URL = _required("DATABASE_URL")
JWT_SECRET = _required("JWT_SECRET")
FERNET_KEY = _required("FERNET_KEY")
SWITCH_SHARED_SECRET = _required("SWITCH_SHARED_SECRET")

JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "30"))
if not 15 <= JWT_EXPIRE_MINUTES <= 30:
    raise RuntimeError("JWT_EXPIRE_MINUTES must be between 15 and 30 (project rule)")

COOKIE_NAME = "token"
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"

# Read from env, NOT gethostbyname() (that returns 127.0.1.1 on Ubuntu).
SERVER_IP = os.getenv("SERVER_IP", "127.0.0.1")

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@vswitchgate.app")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ADMIN_NAME = os.getenv("ADMIN_NAME", "Network Admin")
