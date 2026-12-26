import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger

logger = get_logger("kiln.errors")


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


def get_correlation_id(request: Request) -> str:
    existing = getattr(request.state, "correlation_id", None)
    if isinstance(existing, str) and existing:
        return existing
    cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
    request.state.correlation_id = cid
    return cid


def error_envelope(
    code: str,
    message: str,
    correlation_id: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "correlation_id": correlation_id,
            "details": details or {},
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        cid = get_correlation_id(request)
        return JSONResponse(
            status_code=exc.status_code,
            content=error_envelope(exc.code, exc.message, cid, exc.details),
            headers={"X-Correlation-ID": cid},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        cid = get_correlation_id(request)
        sanitized: list[dict[str, Any]] = []
        for err in exc.errors():
            item = dict(err)
            loc_str = ".".join(str(p).lower() for p in item.get("loc", ()))
            if any(k in loc_str for k in ("api_key", "secret", "token", "password")):
                item.pop("input", None)
                item.pop("ctx", None)
            sanitized.append(item)
        return JSONResponse(
            status_code=422,
            content=error_envelope(
                "VALIDATION_ERROR",
                "Request validation failed.",
                cid,
                {"errors": sanitized},
            ),
            headers={"X-Correlation-ID": cid},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        cid = get_correlation_id(request)
        logger.exception("Unhandled error correlation_id=%s path=%s", cid, request.url.path)
        return JSONResponse(
            status_code=500,
            content=error_envelope(
                "INTERNAL_ERROR",
                "An unexpected internal error occurred.",
                cid,
                {},
            ),
            headers={"X-Correlation-ID": cid},
        )
