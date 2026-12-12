"""Read-only API surface for pipeline discrepancies (CP-15).

This router is a factory, so the shared `app/logguard/main.py` only needs one
added line to expose it::

    from app.logguard.detection.discrepancy.router import build_router as build_discrepancy_router
    router.include_router(build_discrepancy_router(provider), prefix=API_V1)

`main.py` is shared with CP-14 and is therefore NOT modified here. The
endpoints are read-only: CP-15 never re-implements telemetry ingestion.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.logguard.detection.discrepancy.state import DiscrepancyProvider
from app.logguard.detection.discrepancy.views import (
    DiscrepancyView,
    IncidentView,
    incident_view,
    view_for_window,
)

PREFIX = "/pipeline-discrepancies"


def _refresh(provider: DiscrepancyProvider, db: Session) -> None:
    """Ask a live provider to align its trackers with the durable state.

    Optional: a plain read-only provider (tests, docs) has no `refresh` and is
    used as is. The API contract is unchanged.
    """
    refresh = getattr(provider, "refresh", None)
    if refresh is not None:
        refresh(db)


def build_router(provider: DiscrepancyProvider) -> APIRouter:
    """Build the discrepancy router around a read-only provider."""
    # Imported here, not at module level: `app.logguard.api` imports this
    # package's runtime glue, so a top-level import would be circular.
    from app.logguard.api.dependencies import get_db, rate_limit

    router = APIRouter(
        prefix=PREFIX, tags=["log-security"], dependencies=[Depends(rate_limit)]
    )

    @router.get("", response_model=list[DiscrepancyView])
    def list_discrepancies(db: Session = Depends(get_db)) -> list[DiscrepancyView]:
        _refresh(provider, db)
        incidents = provider.list_incidents()
        return [
            view_for_window(analysis, incidents)
            for analysis in provider.list_analyses()
            if analysis.latest is not None
        ]

    @router.get("/incidents", response_model=list[IncidentView])
    def list_discrepancy_incidents(
        db: Session = Depends(get_db),
    ) -> list[IncidentView]:
        _refresh(provider, db)
        return [incident_view(incident) for incident in provider.list_incidents()]

    @router.get("/sources/{source_id}", response_model=DiscrepancyView | None)
    def get_source_discrepancy(
        source_id: str, db: Session = Depends(get_db)
    ) -> DiscrepancyView | None:
        _refresh(provider, db)
        for analysis in provider.list_analyses():
            if analysis.source_id == source_id and analysis.latest is not None:
                return view_for_window(analysis, provider.list_incidents())
        return None

    return router
