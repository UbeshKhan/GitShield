"""LogGuard router factory (GitShield integration).

Mounts all 10 documented routers under `/api/v1` and installs the frozen
error envelope (matrix §4.1): `{detail, status, timestamp}`, generic 500s.

Two embeddings are supported:
- **Standalone** (``create_app()``): builds its own engine/session factory,
  seeds the default pipeline in lifespan. Used by the LogGuard test suite.
- **GitShield** (``build_router()``): returns an APIRouter for the host app
  to mount. The host wires ``app.state.session_factory`` (or relies on the
  lazy default in ``storage.database``). ``init_logguard_db()`` creates the
  schema and seeds the default pipeline; call it from the host lifespan.

Run standalone: `uvicorn app.logguard.main:app --host 127.0.0.1 --port 8000`
from `backend/`.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError

from app.logguard.api import collectors, dashboard, health, incidents, pipelines, simulations, telemetry
from app.logguard.api.errors import envelope_handler, http_exception_handler, unhandled_exception_handler
from app.logguard.detection.discrepancy.router import build_router as build_discrepancy_router
from app.logguard.detection.pipeline_discrepancies import (
    discrepancy_provider,
    warm_trackers,
)
from app.logguard.storage.database import (
    get_default_engine,
    get_default_session_factory,
    init_db,
    session_scope,
)
from app.logguard.storage.repository import StorageRepository

API_V1 = "/api/v1"


def build_router() -> APIRouter:
    """Build the LogGuard router (mount under ``/api/v1`` on the host app)."""
    router = APIRouter()
    router.include_router(health.router, prefix=API_V1)
    router.include_router(telemetry.router, prefix=API_V1)
    router.include_router(simulations.router, prefix=API_V1)
    router.include_router(pipelines.router, prefix=API_V1)
    router.include_router(incidents.router, prefix=API_V1)
    router.include_router(dashboard.router, prefix=API_V1)
    router.include_router(collectors.router, prefix=API_V1)
    # CP-15: read-only pipeline discrepancy surface (no write endpoint).
    router.include_router(build_discrepancy_router(discrepancy_provider), prefix=API_V1)
    return router


def _ensure_owner_column(engine) -> None:
    """Add incidents.owner_id to databases created before ownership landed."""
    from sqlalchemy import inspect, text

    columns = {col["name"] for col in inspect(engine).get_columns("incidents")}
    if "owner_id" in columns:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE incidents ADD COLUMN owner_id VARCHAR"))
        conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_incidents_owner_id ON incidents (owner_id)")
        )


def init_logguard_db(engine=None) -> None:
    """Create the LogGuard schema (if missing) and seed the default pipeline.

    Idempotent. Called from the GitShield app lifespan and from the
    standalone app lifespan.
    """
    eng = engine or get_default_engine()
    init_db(eng)
    _ensure_owner_column(eng)
    factory = get_default_session_factory() if engine is None else None
    if factory is None:
        from app.logguard.storage.database import make_session_factory

        factory = make_session_factory(eng)
    with session_scope(factory) as session:
        StorageRepository(session).ensure_default_pipeline()
        # CP-16.2: rebuild persisted discrepancy trackers, so the read-only
        # API answers with stored windows and open incidents after a restart.
        try:
            warm_trackers(session)
        except Exception:
            import logging

            logging.getLogger(__name__).warning(
                "Could not restore pipeline discrepancy state", exc_info=True
            )


def create_app() -> FastAPI:
    """Standalone LogGuard app (preserved for tests / direct execution)."""
    engine = get_default_engine()
    session_factory = get_default_session_factory()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        init_logguard_db(engine)
        yield

    app = FastAPI(title="LogGuard", version="0.1.0", lifespan=lifespan)
    app.state.engine = engine
    app.state.session_factory = session_factory

    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

    app.include_router(build_router())
    return app


async def _validation_handler(_request: Request, exc: RequestValidationError):
    """Map FastAPI/Pydantic validation failures to the 400 envelope (matrix §4)."""
    errors = exc.errors()
    if errors:
        first = errors[0]
        loc_parts = [str(p) for p in first.get("loc", ()) if p not in ("body", "query", "path")]
        loc = ".".join(loc_parts)
        detail = f"Invalid {loc}: {first.get('msg', 'validation error')}" if loc else first.get("msg", "Validation error")
    else:
        detail = "Validation error"
    return envelope_handler(400, detail)


app = create_app()
