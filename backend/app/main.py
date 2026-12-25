"""Main FastAPI app.

Run from the backend folder:
    uvicorn app.main:app --host 0.0.0.0 --port 8000
API docs page: http://127.0.0.1:8000/docs
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .database import Base, engine
from .deps import AccessLogMiddleware, JWTCookieMiddleware
from .responses import install_error_handlers
from .routers import access_requests, admin, auth, logs, permissions, ports, switch, system, vlans

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("vswitchgate")


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        Base.metadata.create_all(bind=engine)   # creates missing tables; never drops anything
        log.info("Database schema is ready")
    except Exception as exc:  # keep the API up so /health can report database: false
        log.warning("Database not reachable at startup: %s", exc.__class__.__name__)
    yield


app = FastAPI(
    title="VSwitchGate API",
    version="1.0.0",
    description="Managed virtual switch: ports, VLANs, gateways and owner-approved access.",
    lifespan=lifespan,
)
app.add_middleware(JWTCookieMiddleware)
app.add_middleware(AccessLogMiddleware)
install_error_handlers(app)

API = "/api/v1"
for module in (system, auth, vlans, ports, access_requests, permissions, logs, admin, switch):
    app.include_router(module.router, prefix=API)
