"""Consistent JSON error-envelope handling for the public API."""

import logging
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

_CODE_BY_STATUS = {
    400: "INVALID_REQUEST",
    404: "RESOURCE_NOT_FOUND",
    409: "RESOURCE_CONFLICT",
    422: "VALIDATION_ERROR",
}


def _error_payload(
    request: Request, message: str, code: str, details: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Create the contract-standard error envelope without internal diagnostics."""

    error: dict[str, Any] = {"code": code}
    if details:
        error["details"] = details
    return {
        "success": False,
        "message": message,
        "error": error,
        "request_id": getattr(request.state, "request_id", str(uuid4())),
    }


def install_exception_handlers(application: FastAPI) -> None:
    """Install bootstrap exception handlers on a FastAPI application."""

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exception: RequestValidationError
    ) -> JSONResponse:
        """Map request validation failures to the public error contract."""

        details = [
            {"field": ".".join(str(part) for part in error["loc"]), "message": error["msg"]}
            for error in exception.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=_error_payload(_request, "Validation failed.", "VALIDATION_ERROR", details),
        )

    @application.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exception: StarletteHTTPException) -> JSONResponse:
        """Wrap explicitly raised HTTPExceptions (404/409/422/etc.) — and any
        Starlette-internal ones (e.g. from routing) — in the public error contract."""

        code = _CODE_BY_STATUS.get(exception.status_code, "REQUEST_ERROR")
        message = exception.detail if isinstance(exception.detail, str) else "Request failed."
        return JSONResponse(
            status_code=exception.status_code,
            content=_error_payload(request, message, code),
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exception: Exception) -> JSONResponse:
        """Log unexpected failures without exposing internal diagnostics to clients."""

        logger.exception("unhandled_exception", extra={"request_id": getattr(request.state, "request_id", None)})
        return JSONResponse(
            status_code=500,
            content=_error_payload(request, "An internal error occurred.", "INTERNAL_ERROR"),
        )
