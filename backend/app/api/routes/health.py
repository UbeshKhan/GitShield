"""Health-check route."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ... import __version__
from ...config import Settings, get_settings
from ...storage import get_db

router = APIRouter()


@router.get("/health")
def check(settings: Settings = Depends(get_settings)) -> dict:
    """Liveness + basic dependency check.

    Never includes secrets. Reports the effective AI provider and whether
    the SQLite database is reachable.
    """
    db_ok = True
    try:
        get_db()
    except Exception:  # noqa: BLE001
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "app": "gitshield",
        "version": __version__,
        "env": settings.app_env,
        "ai_provider": settings.effective_provider(),
        "github_configured": bool(settings.github_token),
        "database_ok": db_ok,
    }
