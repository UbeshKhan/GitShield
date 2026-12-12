"""API error envelope (Person 3).

All errors use `{detail, status, timestamp}` (matrix §4.1). Timestamps are
ISO 8601 UTC with millisecond precision (matrix A1). 500 responses are
generic — never stack traces or request bodies. 429 responses additionally
carry a `Retry-After` header (matrix §4.1 / A14).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


def _now_iso() -> str:
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def error_body(detail: str, status: int) -> dict:
    return {"detail": detail, "status": status, "timestamp": _now_iso()}


def api_error(status: int, detail: str, headers: dict[str, Any] | None = None) -> HTTPException:
    """Build an HTTPException; optional headers (e.g. 429 `Retry-After`)."""
    return HTTPException(status_code=status, detail=detail, headers=headers)


def envelope_handler(status: int, detail: str, headers: dict[str, Any] | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content=error_body(detail, status), headers=headers)


async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, str) else "Error"
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(detail, exc.status_code),
        headers=getattr(exc, "headers", None),
    )


async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
    return envelope_handler(500, "Internal server error")


async def validation_exception_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Map FastAPI/Pydantic validation failures to the 400 envelope (matrix §4)."""
    errors = exc.errors()
    if errors:
        first = errors[0]
        loc_parts = [str(p) for p in first.get("loc", ()) if p not in ("body", "query", "path")]
        loc = ".".join(loc_parts)
        detail = (
            f"Invalid {loc}: {first.get('msg', 'validation error')}" if loc
            else first.get("msg", "Validation error")
        )
    else:
        detail = "Validation error"
    return envelope_handler(400, detail)
