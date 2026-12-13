"""Storage repository (Person 1).

Thin data-access layer over the SQLAlchemy models. Converts between the
frozen Pydantic models (matrix §1) and storage rows, applying the storage
conventions in `app/storage/models.py` (UUID hex, naive UTC).
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.logguard.models.incident import Incident
from app.logguard.models.pipeline import Pipeline, PipelineStage
from app.logguard.models.telemetry import TelemetryBatch, TelemetryEvent
from app.logguard.storage.models import (
    DetectionEvidenceRow,
    IncidentRow,
    PipelineRow,
    PipelineStageRow,
    RootCauseExplanationRow,
    TelemetryBatchRow,
    TelemetryEventRow,
    utcnow,
    uuid_hex,
)
from uuid import uuid4


def _to_naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class StorageRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # -- pipelines -------------------------------------------------------
    def get_pipeline(self, pipeline_id: UUID) -> PipelineRow | None:
        return self._session.get(PipelineRow, uuid_hex(pipeline_id))

    def list_pipelines(self) -> list[PipelineRow]:
        return list(self._session.scalars(select(PipelineRow).order_by(PipelineRow.created_at)))

    def create_pipeline(self, pipeline: Pipeline) -> PipelineRow:
        row = PipelineRow(
            id=uuid_hex(pipeline.id),
            name=pipeline.name,
            stage_order=[s.name for s in pipeline.stages],
            created_at=_to_naive_utc(pipeline.created_at),
            updated_at=_to_naive_utc(pipeline.updated_at),
        )
        for idx, stage in enumerate(pipeline.stages):
            row.stages.append(
                PipelineStageRow(
                    pipeline_id=row.id,
                    name=stage.name,
                    description=stage.description,
                    order_index=idx,
                )
            )
        self._session.add(row)
        self._session.flush()
        return row

    # -- telemetry -------------------------------------------------------
    def batch_exists(self, batch_id: UUID) -> bool:
        return self._session.get(TelemetryBatchRow, uuid_hex(batch_id)) is not None

    def save_batch(self, batch: TelemetryBatch) -> TelemetryBatchRow:
        row = TelemetryBatchRow(
            id=uuid_hex(batch.batch_id),
            ingestion_time=_to_naive_utc(batch.ingestion_time),
            source=batch.source,
            source_id=batch.source_id,
            batch_metadata=batch.metadata,
        )
        for event in batch.events:
            row.events.append(
                TelemetryEventRow(
                    id=uuid_hex(event.event_id),
                    batch_id=row.id,
                    stage=event.stage,
                    timestamp=_to_naive_utc(event.timestamp),
                    status=event.status,
                    error=event.error,
                    payload=event.payload,
                )
            )
        self._session.add(row)
        self._session.flush()
        return row

    def get_batch(self, batch_id: UUID) -> TelemetryBatchRow | None:
        return self._session.get(TelemetryBatchRow, uuid_hex(batch_id))

    def latest_batch(self) -> TelemetryBatchRow | None:
        return self._session.scalars(
            select(TelemetryBatchRow)
            .order_by(TelemetryBatchRow.ingestion_time.desc())
            .limit(1)
        ).first()

    def count_events_by_stage(self, batch_id: UUID) -> dict[str, int]:
        rows = self._session.execute(
            select(TelemetryEventRow.stage, func.count())
            .where(TelemetryEventRow.batch_id == uuid_hex(batch_id))
            .group_by(TelemetryEventRow.stage)
        ).all()
        return {stage: int(count) for stage, count in rows}

    # -- incidents (CP-3: detection persistence) ---------------------------
    def save_incident(self, incident: Incident, owner_id: str | None = None) -> IncidentRow:
        """Persist an incident and its evidence (blueprint §3)."""
        row = IncidentRow(
            id=uuid_hex(incident.id),
            pipeline_id=uuid_hex(incident.pipeline_id),
            batch_id=uuid_hex(incident.batch_id),
            detected_at=_to_naive_utc(incident.detected_at),
            status=incident.status,
            priority=incident.priority,
            created_by=incident.created_by,
            owner_id=owner_id,
        )
        for ev in incident.evidence:
            row.evidence.append(
                DetectionEvidenceRow(
                    id=uuid_hex(ev.id),
                    incident_id=row.id,
                    type=ev.type,
                    description=ev.description,
                    metrics=ev.metrics,
                    timestamp=_to_naive_utc(ev.timestamp),
                )
            )
        self._session.add(row)
        self._session.flush()
        return row

    # -- root-cause explanations (CP-4: AI explainer persistence) ----------
    def save_explanation(
        self,
        incident_id: UUID,
        *,
        title: str,
        body: str,
        confidence: float,
        evidence_ids: list[str],
        delete_previous: bool = False,
    ) -> RootCauseExplanationRow:
        """Persist a root-cause explanation for an incident (blueprint §5/§3).

        `delete_previous=True` replaces any existing explanation so that at
        most one is attached in the MVP (matrix §1.5). `evidence_ids` are
        stored as hex (storage convention) and projected to dashed UUIDs by
        the API layer.
        """
        incident = self._session.get(IncidentRow, uuid_hex(incident_id))
        if incident is None:
            raise ValueError(f"Cannot save explanation: incident {incident_id} not found")
        if delete_previous:
            for old in list(incident.explanations):
                self._session.delete(old)
            self._session.flush()
        row = RootCauseExplanationRow(
            id=uuid4().hex,
            incident_id=incident.id,
            title=title,
            body=body,
            confidence=confidence,
            evidence_ids=list(evidence_ids),
            created_at=utcnow(),
        )
        self._session.add(row)
        self._session.flush()
        return row

    # -- default pipeline (Milestone 1 seed) ------------------------------
    @staticmethod
    def default_pipeline() -> Pipeline:
        """The standard 4-stage pipeline used until a pipeline registry lands.

        The blueprint schema has no `pipeline_id` on `telemetry_batches`, so
        Milestone 1 associates every batch with this seeded pipeline for the
        health endpoint (matrix A23). Revisit at CP-3 if batch→pipeline
        mapping is frozen differently.
        """
        now = utcnow()
        return Pipeline(
            id=UUID("550e8400-e29b-41d4-a716-446655440010"),
            name="Example Pipeline",
            stages=[
                PipelineStage(name="collector", description="Collects events from sources"),
                PipelineStage(name="transmitter", description="Transmits events downstream"),
                PipelineStage(name="processor", description="Processes events"),
                PipelineStage(name="storage", description="Persists events"),
            ],
            created_at=now,
            updated_at=now,
        )

    def ensure_default_pipeline(self) -> PipelineRow:
        pipeline = self.default_pipeline()
        existing = self.get_pipeline(pipeline.id)
        if existing is not None:
            return existing
        return self.create_pipeline(pipeline)
