"""Every non-2xx response has the contract's body {"error": {"code", "message", "details"}}."""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("meetingone")

_BY_STATUS = {400: "invalid_request", 401: "unauthenticated", 403: "forbidden", 404: "not_found",
              405: "invalid_request", 409: "conflict", 413: "file_too_large", 415: "unsupported_media_type",
              422: "invalid_request", 429: "rate_limited"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details or {}


def not_found(what: str = "meeting") -> ApiError:
    return ApiError(404, "not_found", f"{what} not found")


def forbidden(message: str = "only the host can do this") -> ApiError:
    return ApiError(403, "forbidden", message)


def conflict(message: str, details: dict | None = None) -> ApiError:
    return ApiError(409, "conflict", message, details)


def invalid(message: str, details: dict | None = None) -> ApiError:
    return ApiError(422, "invalid_request", message, details)


def body(code: str, message: str, details: dict | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_req: Request, e: ApiError):
        return JSONResponse(body(e.code, e.message, e.details), status_code=e.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_req: Request, e: RequestValidationError):
        errs = [{"loc": [str(x) for x in err.get("loc", [])], "msg": err.get("msg")} for err in e.errors()]
        return JSONResponse(body("invalid_request", "request is not valid", {"errors": errs}), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_req: Request, e: StarletteHTTPException):
        code = _BY_STATUS.get(e.status_code, "internal_error")
        return JSONResponse(body(code, str(e.detail)), status_code=e.status_code, headers=getattr(e, "headers", None))

    @app.exception_handler(Exception)
    async def _crash(_req: Request, e: Exception):
        log.exception("unhandled error")
        return JSONResponse(body("internal_error", "internal error"), status_code=500)
