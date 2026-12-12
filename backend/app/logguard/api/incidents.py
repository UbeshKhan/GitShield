"""Incidents router (Person 3).

- GET /incidents: list with derived `summary` projection (matrix A10).
- GET /incidents/{id}: detail with evidence[] + explanation (404 unknown).
- POST /incidents/{id}/explain: 404 unknown; 409 if an explanation exists
  and `force` is not true (matrix A13). The explainer (CP-4) is the live
  Groq client with a deterministic fallback (blueprint §5): a provider
  failure falls back to confidence `0.5` and never 500s the endpoint.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.logguard.api.dependencies import get_db, rate_limit, require_api_key
from app.logguard.api.dto import (
    ExplanationDTO,
    IncidentDetailDTO,
    IncidentSummaryDTO,
    _explanation_to_dto,
    incident_to_detail,
    incident_to_summary,
)
from app.logguard.api.errors import api_error
from app.logguard.intelligence.ai_explainer import explain_incident as generate_explanation
from app.logguard.storage.models import IncidentRow
from app.logguard.storage.repository import StorageRepository

router = APIRouter(prefix="/incidents", tags=["incidents"])


def _parse_incident_id(raw: str) -> UUID:
    try:
        return UUID(raw)
    except (ValueError, AttributeError) as exc:
        raise api_error(400, "Invalid incident id: must be a UUID") from exc


def _load_incident(db: Session, incident_id: UUID) -> IncidentRow | None:
    return db.scalars(
        select(IncidentRow)
        .options(
            selectinload(IncidentRow.evidence),
            selectinload(IncidentRow.explanations),
            selectinload(IncidentRow.pipeline),
        )
        .where(IncidentRow.id == incident_id.hex)
    ).first()


@router.get("", response_model=list[IncidentSummaryDTO], dependencies=[Depends(rate_limit)])
def list_incidents(db: Session = Depends(get_db)) -> list[IncidentSummaryDTO]:
    rows = db.scalars(
        select(IncidentRow)
        .options(selectinload(IncidentRow.evidence))
        .order_by(IncidentRow.detected_at.desc())
    ).all()
    return [incident_to_summary(row) for row in rows]


@router.get("/{incident_id}", response_model=IncidentDetailDTO, dependencies=[Depends(rate_limit)])
def get_incident(incident_id: str, db: Session = Depends(get_db)) -> IncidentDetailDTO:
    parsed = _parse_incident_id(incident_id)
    row = _load_incident(db, parsed)
    if row is None:
        raise api_error(404, f"Incident {parsed} not found")
    return incident_to_detail(row)


@router.post(
    "/{incident_id}/explain",
    response_model=ExplanationDTO,
    dependencies=[Depends(rate_limit), Depends(require_api_key)],
)
def explain_incident(
    incident_id: str,
    request: Request,
    payload: dict = Body(default={}),
    db: Session = Depends(get_db),
) -> ExplanationDTO:
    parsed = _parse_incident_id(incident_id)
    force = payload.get("force", False) if isinstance(payload, dict) else False
    if not isinstance(force, bool):
        raise api_error(400, "Invalid body: 'force' must be a boolean")

    row = _load_incident(db, parsed)
    if row is None:
        raise api_error(404, f"Incident {parsed} not found")
    if row.explanations and not force:
        raise api_error(
            409,
            f"Explanation already exists for incident {parsed}; resend with force=true to regenerate",
        )

    # CP-4: live Groq explanation with deterministic fallback (blueprint §5).
    # A provider failure falls back to confidence 0.5 and never 500s the
    # endpoint; incident creation is unaffected.
    evidence_units = [
        {"type": e.type, "metrics": e.metrics or {}, "description": e.description}
        for e in row.evidence
    ]
    pipeline_payload = {
        "name": row.pipeline.name,
        "stages": [s.name for s in row.pipeline.stages],
    }
    client_ip = request.client.host if request.client else "internal"
    result = generate_explanation(
        incident_id=parsed,
        evidence=evidence_units,
        pipeline=pipeline_payload,
        client_ip=client_ip,
    )

    repo = StorageRepository(db)
    explanation_row = repo.save_explanation(
        parsed,
        title=result.title,
        body=result.body,
        confidence=result.confidence,
        evidence_ids=[e.id for e in row.evidence],
        delete_previous=force,
    )
    return _explanation_to_dto(explanation_row)
