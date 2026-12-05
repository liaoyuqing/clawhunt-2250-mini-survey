"""Domain errors and the JSON error envelope used by both endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse


class ApiError(Exception):
    """Raised by the service layer; rendered as ``{"code", "message", ...}``."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}

    def to_body(self) -> dict[str, Any]:
        body: dict[str, Any] = {"code": self.code, "message": self.message}
        body.update(self.details)
        return body


async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.to_body())


class ErrorCode:
    """Machine readable codes returned to the mini-program client."""

    UNAUTHENTICATED = "UNAUTHENTICATED"
    IDENTITY_REQUIRES_GATEWAY = "IDENTITY_REQUIRES_GATEWAY"
    EVENT_NOT_FOUND = "EVENT_NOT_FOUND"
    NOT_ELIGIBLE = "NOT_ELIGIBLE"
    NOT_OPEN = "NOT_OPEN"
    CLOSED = "CLOSED"
    ALREADY_SUBMITTED = "ALREADY_SUBMITTED"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"

