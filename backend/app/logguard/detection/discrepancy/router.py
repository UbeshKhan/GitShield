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

from app.logguard.api.dependencies import rate_limit
from app.logguard.detection.discrepancy.state import DiscrepancyProvider
from app.logguard.detection.discrepancy.views import (
    DiscrepancyView,
    IncidentView,
    incident_view,
    view_for_window,
)

PREFIX = "/pipeline-discrepancies"


def build_router(provider: DiscrepancyProvider) -> APIRouter:
    """Build the discrepancy router around a read-only provider."""
    router = APIRouter(
        prefix=PREFIX, tags=["log-security"], dependencies=[Depends(rate_limit)]
    )

    @router.get("", response_model=list[DiscrepancyView])
    def list_discrepancies() -> list[DiscrepancyView]:
        incidents = provider.list_incidents()
        return [
            view_for_window(analysis, incidents)
            for analysis in provider.list_analyses()
            if analysis.latest is not None
        ]

    @router.get("/incidents", response_model=list[IncidentView])
    def list_discrepancy_incidents() -> list[IncidentView]:
        return [incident_view(incident) for incident in provider.list_incidents()]

    @router.get("/sources/{source_id}", response_model=DiscrepancyView | None)
    def get_source_discrepancy(source_id: str) -> DiscrepancyView | None:
        for analysis in provider.list_analyses():
            if analysis.source_id == source_id and analysis.latest is not None:
                return view_for_window(analysis, provider.list_incidents())
        return None

    return router
