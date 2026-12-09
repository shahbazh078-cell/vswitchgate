"""One JSON envelope for every response.

Success: {"success": true,  "data": {...},  "error": null}
Failure: {"success": false, "data": null,   "error": {"code": "...", "message": "...", "details": ...}}
"""
import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("vswitchgate")

DEFAULT_CODES = {
    400: "BAD_REQUEST", 401: "NOT_AUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED", 409: "CONFLICT", 500: "INTERNAL_ERROR", 503: "SERVICE_UNAVAILABLE",
}


class ApiError(Exception):
    def __init__(self, status_code: int, message: str, code: str | None = None, details=None):
        self.status_code = status_code
        self.message = message
        self.code = code or DEFAULT_CODES.get(status_code, "ERROR")
        self.details = details


def ok(data=None, status_code: int = 200) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"success": True, "data": jsonable_encoder(data), "error": None},
    )


def fail(status_code: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "success": False, "data": None,
            "error": {"code": code, "message": message, "details": jsonable_encoder(details)},
        },
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return fail(exc.status_code, exc.code, exc.message, exc.details)

    # FastAPI's default for bad input is 422; the project requires 400.
    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        details = [
            {"field": ".".join(str(p) for p in err["loc"] if p != "body"), "message": err["msg"]}
            for err in exc.errors()
        ]
        return fail(400, "VALIDATION_ERROR", "Request validation failed", details)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        return fail(exc.status_code, DEFAULT_CODES.get(exc.status_code, "ERROR"), str(exc.detail))

    @app.exception_handler(OperationalError)
    async def _db_down(_: Request, exc: OperationalError):
        log.error("Database unavailable: %s", str(exc).splitlines()[0])
        return fail(500, "DATABASE_UNAVAILABLE", "Database is not reachable right now")

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log.exception("Unhandled error: %s", exc)
        return fail(500, "INTERNAL_ERROR", "Internal server error")
