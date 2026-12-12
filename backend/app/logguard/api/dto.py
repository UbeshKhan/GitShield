"""API DTOs (Person 3).

Response shapes follow LOGGUARD_API_CONTRACTS.md with the matrix freezes:
- A11: `POST /telemetry/batches` returns `batch_id` + `count` (not `id`).
- A8: pipeline `stages` projected to string names in API responses.
- A10: incident list items carry a derived `summary`; detail evidence omits
  `incident_id` (projection); explanation omits `incident_id`/`created_at`.
- A23: pipeline health with no batches -> `status: "unknown"`,
  `last_batch_time: null`, zeroed `<stage>_events` metrics.
- A9: collector `api_endpoint` is a DTO-only optional field (Vector
  observability API, default 8686, disabled by default — never required).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.logguard.models.pipeline import Pipeline
from app.logguard.storage.models import (
    CollectorRow,
    DetectionEvidenceRow,
    IncidentRow,
    PipelineRow,
    RootCauseExplanationRow,
    TelemetryBatchRow,
    uuid_str,
)


def iso_ms(value: datetime | None) -> str | None:
    """Render naive-UTC storage datetimes as ISO 8601 UTC, ms precision."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{value.microsecond // 1000:03d}Z"


# ---------------------------------------------------------------------------
# Pipelines
# ---------------------------------------------------------------------------

class PipelineDTO(BaseModel):
    id: str
    name: str
    stages: list[str]  # A8 projection: string names
    created_at: str
    updated_at: str


def pipeline_to_dto(row: PipelineRow) -> PipelineDTO:
    return PipelineDTO(
        id=uuid_str(row.id),
        name=row.name,
        stages=[s.name for s in row.stages],
        created_at=iso_ms(row.created_at) or "",
        updated_at=iso_ms(row.updated_at) or "",
    )


def pipeline_model_to_dto(pipeline: Pipeline) -> PipelineDTO:
    return PipelineDTO(
        id=str(pipeline.id),
        name=pipeline.name,
        stages=[s.name for s in pipeline.stages],
        created_at=iso_ms(pipeline.created_at) or "",
        updated_at=iso_ms(pipeline.updated_at) or "",
    )


class PipelineHealthDTO(BaseModel):
    pipeline_id: str
    status: str  # "healthy" | "unknown" (A23)
    last_batch_time: str | None
    metrics: dict[str, int]


def pipeline_health(row: PipelineRow, latest_batch: TelemetryBatchRow | None,
                    stage_counts: dict[str, int]) -> PipelineHealthDTO:
    metrics = {f"{stage.name}_events": int(stage_counts.get(stage.name, 0)) for stage in row.stages}
    if latest_batch is None:
        return PipelineHealthDTO(
            pipeline_id=uuid_str(row.id),
            status="unknown",
            last_batch_time=None,
            metrics=metrics,
        )
    return PipelineHealthDTO(
        pipeline_id=uuid_str(row.id),
        status="healthy",
        last_batch_time=iso_ms(latest_batch.ingestion_time),
        metrics=metrics,
    )


# ---------------------------------------------------------------------------
# Incidents
# ---------------------------------------------------------------------------

class IncidentSummaryDTO(BaseModel):
    id: str
    pipeline_id: str
    batch_id: str
    detected_at: str
    status: str
    priority: str
    summary: str  # A10 derived projection


class EvidenceDTO(BaseModel):
    id: str
    type: str
    description: str
    metrics: dict[str, Any]
    timestamp: str


class ExplanationDTO(BaseModel):
    id: str
    title: str
    body: str
    confidence: float
    evidence_ids: list[str]


class IncidentDetailDTO(BaseModel):
    id: str
    pipeline_id: str
    batch_id: str
    detected_at: str
    status: str
    priority: str
    evidence: list[EvidenceDTO]
    explanation: ExplanationDTO | None = None


def _evidence_to_dto(row: DetectionEvidenceRow) -> EvidenceDTO:
    return EvidenceDTO(
        id=uuid_str(row.id),
        type=row.type,
        description=row.description,
        metrics=row.metrics or {},
        timestamp=iso_ms(row.timestamp) or "",
    )


def _explanation_to_dto(row: RootCauseExplanationRow) -> ExplanationDTO:
    return ExplanationDTO(
        id=uuid_str(row.id),
        title=row.title,
        body=row.body,
        confidence=row.confidence,
        evidence_ids=[uuid_str(e) for e in (row.evidence_ids or [])],
    )


def incident_to_summary(row: IncidentRow) -> IncidentSummaryDTO:
    summary = row.evidence[0].description if row.evidence else "Incident detected"
    return IncidentSummaryDTO(
        id=uuid_str(row.id),
        pipeline_id=uuid_str(row.pipeline_id),
        batch_id=uuid_str(row.batch_id),
        detected_at=iso_ms(row.detected_at) or "",
        status=row.status,
        priority=row.priority,
        summary=summary,
    )


def incident_to_detail(row: IncidentRow) -> IncidentDetailDTO:
    explanation = _explanation_to_dto(row.explanations[0]) if row.explanations else None
    return IncidentDetailDTO(
        id=uuid_str(row.id),
        pipeline_id=uuid_str(row.pipeline_id),
        batch_id=uuid_str(row.batch_id),
        detected_at=iso_ms(row.detected_at) or "",
        status=row.status,
        priority=row.priority,
        evidence=[_evidence_to_dto(e) for e in row.evidence],
        explanation=explanation,
    )


# ---------------------------------------------------------------------------
# Collectors
# ---------------------------------------------------------------------------

class CollectorDTO(BaseModel):
    id: str
    name: str
    type: str
    host: str
    metrics_endpoint: str
    api_endpoint: str | None = None  # A9 DTO-only (8686, disabled by default)
    last_seen: str | None = None


def collector_to_dto(row: CollectorRow) -> CollectorDTO:
    api_endpoint = None
    if row.type == "vector":
        api_endpoint = f"http://{row.host}:8686/"
    return CollectorDTO(
        id=uuid_str(row.id),
        name=row.name,
        type=row.type,
        host=row.host,
        metrics_endpoint=row.metrics_endpoint,
        api_endpoint=api_endpoint,
        last_seen=iso_ms(row.last_seen),
    )


# ---------------------------------------------------------------------------
# Dashboard / telemetry / simulations
# ---------------------------------------------------------------------------

class DashboardSummaryDTO(BaseModel):
    total_incidents: int
    open_incidents: int
    high_priority: int
    last_update: str


class BatchAcceptedDTO(BaseModel):
    batch_id: str  # A11 freeze: batch_id + count (not `id`)
    ingestion_time: str
    source: str
    source_id: str
    count: int


class SimulationRunDTO(BaseModel):
    simulation_id: str
    start_time: str
    status: str = "running"


class ExplainRequest(BaseModel):
    force: bool = False


class HealthDTO(BaseModel):
    status: str = "ok"
