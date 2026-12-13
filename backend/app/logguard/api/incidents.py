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
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.logguard.api.dependencies import get_db, rate_limit, require_api_key, viewer_owner
from app.logguard.api.dto import (
    ExplanationDTO,
    IncidentDetailDTO,
    IncidentSummaryDTO,
    _explanation_to_dto,
    incident_to_detail,
    incident_to_summary,
)
from app.logguard.api.errors import api_error
from app.logguard.storage.models import IncidentRow
from app.logguard.storage.repository import StorageRepository

def generate_explanation(*args, **kwargs):
    from app.logguard.intelligence.ai_explainer import explain_incident
    return explain_incident(*args, **kwargs)

router = APIRouter(prefix="/incidents", tags=["incidents"])


def _parse_incident_id(raw: str) -> UUID:
    try:
        return UUID(raw)
    except (ValueError, AttributeError) as exc:
        raise api_error(400, "Invalid incident id: must be a UUID") from exc


def _scope(owner: str | None):
    """Owner filter: own incidents plus shared system incidents (owner NULL)."""
    if owner:
        return or_(IncidentRow.owner_id == owner, IncidentRow.owner_id.is_(None))
    return IncidentRow.owner_id.is_(None)


def _load_incident(db: Session, incident_id: UUID, owner: str | None = None) -> IncidentRow | None:
    return db.scalars(
        select(IncidentRow)
        .options(
            selectinload(IncidentRow.evidence),
            selectinload(IncidentRow.explanations),
            selectinload(IncidentRow.pipeline),
        )
        .where(IncidentRow.id == incident_id.hex)
        .where(_scope(owner))
    ).first()


@router.get("", response_model=list[IncidentSummaryDTO], dependencies=[Depends(rate_limit)])
def list_incidents(
    db: Session = Depends(get_db), owner: str | None = Depends(viewer_owner)
) -> list[IncidentSummaryDTO]:
    rows = db.scalars(
        select(IncidentRow)
        .options(selectinload(IncidentRow.evidence))
        .where(_scope(owner))
        .order_by(IncidentRow.detected_at.desc())
    ).all()
    return [incident_to_summary(row) for row in rows]


@router.get("/{incident_id}", response_model=IncidentDetailDTO, dependencies=[Depends(rate_limit)])
def get_incident(
    incident_id: str,
    db: Session = Depends(get_db),
    owner: str | None = Depends(viewer_owner),
) -> IncidentDetailDTO:
    parsed = _parse_incident_id(incident_id)
    row = _load_incident(db, parsed, owner)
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
    owner: str | None = Depends(viewer_owner),
) -> ExplanationDTO:
    parsed = _parse_incident_id(incident_id)
    force = payload.get("force", False) if isinstance(payload, dict) else False
    if not isinstance(force, bool):
        raise api_error(400, "Invalid body: 'force' must be a boolean")

    row = _load_incident(db, parsed, owner)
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


@router.get(
    "/{incident_id}/root-cause",
    dependencies=[Depends(rate_limit)],
)
def get_root_cause(
    incident_id: str,
    db: Session = Depends(get_db),
    owner: str | None = Depends(viewer_owner),
) -> dict:
    """Return structured root-cause analysis (CP-16) for an incident.

    Aggregates CP-14 (disappearance) and CP-15 (discrepancy) evidence to
    produce a categorised, confidence-scored, timeline-enriched explanation
    with recommended actions. Falls back to deterministic analysis when the
    AI provider is unavailable.
    """
    from app.logguard.intelligence.rca_engine import analyze_incident
    from app.logguard.models.incident import Incident
    from app.logguard.models.detection import DetectionEvidence

    parsed = _parse_incident_id(incident_id)
    row = _load_incident(db, parsed, owner)
    if row is None:
        raise api_error(404, f"Incident {parsed} not found")

    # Build the Pydantic Incident model from the DB row
    evidence = [
        DetectionEvidence(
            id=e.id,
            incident_id=e.incident_id,
            type=e.type,
            description=e.description,
            metrics=e.metrics or {},
            timestamp=e.timestamp,
        )
        for e in row.evidence
    ]
    incident = Incident(
        id=row.id,
        pipeline_id=row.pipeline_id,
        batch_id=row.batch_id,
        detected_at=row.detected_at,
        status=row.status,
        evidence=evidence,
        priority=row.priority,
        created_by=row.created_by,
    )
    repo = StorageRepository(db)
    result = analyze_incident(incident, repo)
    return result
