"""FastAPI application factory and ASGI entrypoint.

Start the server with::

    uvicorn app.main:app --reload --app-dir backend
"""

from __future__ import annotations

import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from . import __app_name__, __version__
from .api.routes import analysis, github, health, reports, auth
from .api.routes import settings as settings_routes
from .config import get_settings
from .llm.base import ProviderUnavailableError
from .logguard.api.errors import (
    http_exception_handler,
    unhandled_exception_handler,
)
from .logguard.main import build_router as build_logguard_router
from .storage import get_db, init_db
from .utils.file_filter import SUPPORTED_SOURCE_EXTENSIONS
from .utils.logging import configure_logging


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Simple in-memory per-IP rate limiter.

    Applies to all POST requests. Configured via Settings.rate_limit_per_minute.
    When the limit is 0, rate limiting is disabled.
    """

    def __init__(self, app: Any, max_per_minute: int = 10) -> None:
        super().__init__(app)
        self.max_per_minute = max_per_minute
        self._hits: dict[str, list[float]] = defaultdict(list)

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        # Only enforce on POST requests when rate limiting is enabled.
        if self.max_per_minute <= 0 or request.method != "POST":
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        now = time.monotonic()

        # Evict hits older than 60 seconds.
        self._hits[client_ip] = [t for t in self._hits[client_ip] if now - t < 60]

        if len(self._hits[client_ip]) >= self.max_per_minute:
            return Response(
                content='{"detail":"Rate limit exceeded. Try again later."}',
                status_code=429,
                media_type="application/json",
                headers={"Retry-After": "60"},
            )

        self._hits[client_ip].append(now)
        return await call_next(request)


class RequestBodySizeMiddleware(BaseHTTPMiddleware):
    """Rejects requests with body larger than the configured limit."""

    def __init__(self, app: Any, max_bytes: int = 1_048_576) -> None:
        super().__init__(app)
        self.max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        content_length = int(request.headers.get("Content-Length", 0))
        if content_length > self.max_bytes:
            return Response(
                content='{"detail":"Request body too large"}',
                status_code=413,
                media_type="application/json",
            )
        return await call_next(request)


def _ensure_dirs() -> None:
    """Make sure local data / report directories exist.

    A PostgreSQL ``DATABASE_URL`` needs no local database directory.
    """
    settings = get_settings()
    if not settings.database_url:
        Path(settings.database_path).parent.mkdir(parents=True, exist_ok=True)
    Path(settings.reports_dir).mkdir(parents=True, exist_ok=True)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.debug)
    if settings.app_env == "production" and not settings.database_url:
        raise RuntimeError(
            "DATABASE_URL is required when APP_ENV=production. "
            "GitShield will not fall back to SQLite in production."
        )
    _ensure_dirs()
    init_db()

    # LogGuard feature schema + default pipeline (idempotent; no-op when the
    # tables already exist). Imported lazily so a missing optional dependency
    # can never break the core GitShield app at import time.
    try:
        from .logguard.main import init_logguard_db

        init_logguard_db()
    except Exception:  # noqa: BLE001 - LogGuard is additive; never break GitShield
        import logging

        logging.getLogger(__name__).warning(
            "LogGuard DB initialization failed; /api/v1 endpoints may be unavailable",
            exc_info=True,
        )

    app = FastAPI(
        title=__app_name__,
        version=__version__,
        description=(
            "GitShield analyzes a GitHub repository read-only: it detects bugs, "
            "security vulnerabilities and quality issues, evaluates dependencies, "
            "and produces a prioritized report. Nothing is modified or pushed."
        ),
    )

    # Middleware (outermost first).
    app.add_middleware(RequestBodySizeMiddleware, max_bytes=settings.max_request_body_bytes)
    app.add_middleware(RateLimitMiddleware, max_per_minute=settings.rate_limit_per_minute)
    app.add_middleware(
        CORSMiddleware,
        # The browser sends a Supabase Bearer token, not a cookie. Credentials
        # are therefore not enabled; origins stay an explicit list.
        allow_origins=settings.allowed_cors_origins(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["*"],
    )

    app.include_router(health.router, tags=["system"])
    app.include_router(github.router, prefix="/github", tags=["github"])
    app.include_router(analysis.router, prefix="/analysis", tags=["analysis"])
    app.include_router(reports.router, prefix="/reports", tags=["reports"])
    # The auth router already carries the /auth prefix.
    app.include_router(auth.router, tags=["authentication"])
    app.include_router(settings_routes.router, tags=["settings"])

    # LogGuard (log security) feature — mounted under /api/v1 with its frozen
    # contracts unchanged. Lazily initializes its own schema/pipeline on the
    # first request via the module-level default factory (see
    # app/logguard/api/dependencies.py:get_db), so no startup hook is needed
    # here and existing GitShield behavior is untouched.
    app.include_router(build_logguard_router())

    # Install LogGuard's frozen error envelope on the host app so LogGuard
    # responses (400/401/403/404/409/429/500) use {detail, status, timestamp}
    # with generic 500s, matching the standalone LogGuard app (matrix §4.1).
    # LogGuard performs manual validation via api_error() (raises HTTPException),
    # so http_exception_handler covers its frozen 400 envelope; GitShield's own
    # FastAPI default validation behavior (422) is intentionally preserved.
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

    @app.exception_handler(ProviderUnavailableError)
    async def provider_unavailable_handler(
        request: Request, exc: ProviderUnavailableError
    ) -> JSONResponse:
        """Report a selected-but-unusable AI provider as a clear 503 error."""
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.get("/", include_in_schema=False)
    def root() -> dict:
        return {
            "name": __app_name__,
            "version": __version__,
            "docs": "/docs",
            "health": "/health",
            "ai_provider": settings.effective_provider(),
        }

    @app.get("/meta", tags=["system"])
    def meta() -> dict:
        """Expose non-sensitive runtime metadata (never includes secrets)."""
        settings = get_settings()
        db = get_db()
        stored = db.get_setting("ai_provider")
        provider = stored or settings.ai_provider
        return {
            "app_env": settings.app_env,
            "ai_provider": provider,
            "ai_model": settings.resolved_model(provider),
            "github_token_configured": bool(settings.github_token),
            "gemini_configured": bool(settings.gemini_api_key),
            "groq_configured": bool(settings.groq_api_key),
            "adaption_configured": bool(settings.adaption_api_key),
            "supported_source_extensions": sorted(SUPPORTED_SOURCE_EXTENSIONS),
        }

    return app


app = create_app()
