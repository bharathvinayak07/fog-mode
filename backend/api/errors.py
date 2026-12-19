from __future__ import annotations

from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class FogModeAPIError(Exception):
    """Application-level API error rendered with a consistent structured envelope."""

    def __init__(
        self,
        status_code: int,
        error_code: str,
        message: str,
        *,
        context: Optional[dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        self.context = context or {}


def error_payload(
    error_code: str,
    message: str,
    status_code: int,
    *,
    context: Optional[dict[str, Any]] = None,
    detail: Any = None,
) -> dict[str, Any]:
    return {
        "detail": message if detail is None else detail,
        "error": {
            "code": error_code,
            "message": message,
            "status_code": status_code,
            "context": context or {},
        },
    }


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(FogModeAPIError)
    async def handle_api_error(_request: Request, exc: FogModeAPIError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(
                exc.error_code,
                exc.message,
                exc.status_code,
                context=exc.context,
            ),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "HTTP error"
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(
                f"HTTP_{exc.status_code}",
                message,
                exc.status_code,
                detail=exc.detail,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = jsonable_encoder(exc.errors())
        return JSONResponse(
            status_code=422,
            content=error_payload(
                "VALIDATION_ERROR",
                "Request validation failed.",
                422,
                context={"errors": errors},
                detail=errors,
            ),
        )
