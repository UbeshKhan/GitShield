"""FastAPI application factory and ASGI entrypoint.

Start the server with::

    uvicorn app.main:app --reload --app-dir backend
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import __app_name__, __version__
from .api.routes import analysis, github, health, reports
from .config import get_settings
from .storage import init_db
from .utils.file_filter import SUPPORTED_SOURCE_EXTENSIONS
from .utils.logging import configure_logging


def _ensure_dirs() -> None:
    """Make sure local data / report directories exist."""
    settings = get_settings()
    Path(settings.database_path).parent.mkdir(parents=True, exist_ok=True)
    Path(settings.reports_dir).mkdir(parents=True, exist_ok=True)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.debug)
    _ensure_dirs()
    init_db()

    app = FastAPI(
        title=__app_name__,
        version=__version__,
        description=(
            "GitShield analyzes a GitHub repository read-only: it detects bugs, "
            "security vulnerabilities and quality issues, evaluates dependencies, "
            "and produces a prioritized report. Nothing is modified or pushed."
        ),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_cors_origins(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["*"],
    )

    app.include_router(health.router, tags=["system"])
    app.include_router(github.router, prefix="/github", tags=["github"])
    app.include_router(analysis.router, prefix="/analysis", tags=["analysis"])
    app.include_router(reports.router, prefix="/reports", tags=["reports"])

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
        return {
            "app_env": settings.app_env,
            "ai_provider": settings.effective_provider(),
            "ai_model": settings.resolved_model(),
            "github_token_configured": bool(settings.github_token),
            "supported_source_extensions": sorted(SUPPORTED_SOURCE_EXTENSIONS),
        }

    return app


app = create_app()
