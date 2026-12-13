"""SQLAlchemy ORM models (Person 1).

Frozen schema source: LOGGUARD_IMPLEMENTATION_BLUEPRINT.md §3 (8 tables, FKs,
indexes). Column names follow the blueprint exactly; UUIDs are stored as
CHAR(32) (hex without dashes) and datetimes as naive UTC (the API layer
renders ISO 8601 UTC with millisecond precision, matrix A1).

Note: the blueprint stores `TelemetryBatch.batch_id` in `telemetry_batches.id`.
"""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    JSON,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Naive UTC now (storage convention; API renders with Z suffix)."""
    return datetime.now(UTC).replace(tzinfo=None)


def _uuid() -> str:
    return uuid4().hex


class Base(DeclarativeBase):
    pass


class PipelineRow(Base):
    __tablename__ = "pipelines"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String, nullable=False)
    stage_order: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)

    stages: Mapped[list[PipelineStageRow]] = relationship(
        back_populates="pipeline", cascade="all, delete-orphan", order_by="PipelineStageRow.order_index"
    )
    incidents: Mapped[list[IncidentRow]] = relationship(back_populates="pipeline")


class PipelineStageRow(Base):
    __tablename__ = "pipeline_stages"
    __table_args__ = (UniqueConstraint("pipeline_id", "name", name="uq_pipeline_stage_name"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    pipeline_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("pipelines.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    pipeline: Mapped[PipelineRow] = relationship(back_populates="stages")


class TelemetryBatchRow(Base):
    __tablename__ = "telemetry_batches"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    ingestion_time: Mapped[datetime] = mapped_column(nullable=False, index=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    source_id: Mapped[str] = mapped_column(String, nullable=False)
    batch_metadata: Mapped[dict | None] = mapped_column("metadata", JSON, nullable=True)

    events: Mapped[list[TelemetryEventRow]] = relationship(
        back_populates="batch", cascade="all, delete-orphan"
    )
    incidents: Mapped[list[IncidentRow]] = relationship(back_populates="batch")


class TelemetryEventRow(Base):
    __tablename__ = "telemetry_events"
    __table_args__ = (UniqueConstraint("batch_id", "id", name="uq_batch_event_id"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    batch_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("telemetry_batches.id"), nullable=False, index=True
    )
    stage: Mapped[str] = mapped_column(String, nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(nullable=False, index=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    error: Mapped[str | None] = mapped_column(String, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    batch: Mapped[TelemetryBatchRow] = relationship(back_populates="events")


class IncidentRow(Base):
    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    pipeline_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("pipelines.id"), nullable=False, index=True
    )
    batch_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("telemetry_batches.id"), nullable=False, index=True
    )
    detected_at: Mapped[datetime] = mapped_column(nullable=False, index=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="open")
    priority: Mapped[str] = mapped_column(String, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String, nullable=True)
    #: Supabase user id of the owner. NULL means system/collector data that is
    #: visible to unauthenticated API clients and to every signed-in user.
    owner_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)

    pipeline: Mapped[PipelineRow] = relationship(back_populates="incidents")
    batch: Mapped[TelemetryBatchRow] = relationship(back_populates="incidents")
    evidence: Mapped[list[DetectionEvidenceRow]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    explanations: Mapped[list[RootCauseExplanationRow]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )


class DetectionEvidenceRow(Base):
    __tablename__ = "detection_evidence"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    incident_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("incidents.id"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    metrics: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    timestamp: Mapped[datetime] = mapped_column(nullable=False)

    incident: Mapped[IncidentRow] = relationship(back_populates="evidence")


class RootCauseExplanationRow(Base):
    __tablename__ = "rootcause_explanations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    incident_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("incidents.id"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    evidence_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(nullable=False, index=True)

    incident: Mapped[IncidentRow] = relationship(back_populates="explanations")


class CollectorRow(Base):
    __tablename__ = "collectors"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String, nullable=False)
    type: Mapped[str] = mapped_column(String, nullable=False)
    host: Mapped[str] = mapped_column(String, nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    metrics_endpoint: Mapped[str] = mapped_column(String, nullable=False)
    last_seen: Mapped[datetime | None] = mapped_column(nullable=True)


class DiscrepancyWindowRow(Base):
    """Durable CP-15 window sample (CP-16.2).

    One row per (pipeline, source, window_start). A re-delivery of the same
    window updates the row with merged counts, so duplicate batches can never
    create a second window or corrupt a counter.
    """

    __tablename__ = "pipeline_discrepancy_windows"
    __table_args__ = (
        UniqueConstraint(
            "pipeline_id", "source_id", "window_start", name="uq_pdw_window"
        ),
        Index("ix_pdw_source", "pipeline_id", "source_id", "window_start"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    pipeline_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("pipelines.id"), nullable=False
    )
    source_id: Mapped[str] = mapped_column(String, nullable=False)
    window_start: Mapped[datetime] = mapped_column(nullable=False)
    window_end: Mapped[datetime] = mapped_column(nullable=False)
    counts: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    received_at: Mapped[datetime | None] = mapped_column(nullable=True)
    is_final: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class DiscrepancyIncidentStateRow(Base):
    """Durable CP-15 tracker state for one dedup key (CP-16.2).

    Keeps the open incident identity and its counters, so a restart resumes the
    same incident instead of opening a duplicate. `incident_row_id` points at
    the frozen `incidents` row that displays it.
    """

    __tablename__ = "pipeline_discrepancy_incidents"
    __table_args__ = (Index("ix_pdi_status", "status"),)

    dedup_key: Mapped[str] = mapped_column(String, primary_key=True)
    pipeline_id: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[str] = mapped_column(String, nullable=False)
    incident_id: Mapped[str] = mapped_column(String(32), nullable=False)
    incident_row_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    from_stage: Mapped[str] = mapped_column(String, nullable=False)
    to_stage: Mapped[str] = mapped_column(String, nullable=False)
    first_discrepancy_stage: Mapped[str] = mapped_column(String, nullable=False)
    state: Mapped[str] = mapped_column(String, nullable=False)
    priority: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    recovery_status: Mapped[str] = mapped_column(String, nullable=False)
    detected_at: Mapped[datetime] = mapped_column(nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(nullable=False, index=True)
    recovered_at: Mapped[datetime | None] = mapped_column(nullable=True)
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    peak_discrepancy_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    missing_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expected_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    persistent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sudden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    location_certain: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class DiscrepancyPipelineStateRow(Base):
    """Per-pipeline coordination row for CP-15 writes (CP-16.3).

    ``version`` is bumped in the same transaction that writes windows and
    incident state. A worker that finds a different version rehydrates its
    tracker from the database, so no process evaluates a stale history and no
    counter update is lost between workers.
    """

    __tablename__ = "pipeline_discrepancy_state"

    pipeline_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("pipelines.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)

class DiscrepancyProcessingJobRow(Base):
    """Durable CP-15 processing job / outbox row (CP-16.3.1).

    One row per ingested telemetry batch that needs CP-15 discrepancy
    evaluation. Created in the same transaction as the telemetry batch, so a
    committed batch can never be left without a durable pending record.

    Workers claim jobs with a lease. If a worker crashes or the lease expires,
    another worker can reclaim the job. Attempts are bounded; exhausted jobs
    move to ``failed`` (terminal) and remain visible for operators.
    """

    __tablename__ = "pipeline_discrepancy_jobs"
    __table_args__ = (
        UniqueConstraint("batch_id", "pipeline_id", name="uq_pdj_batch_pipeline"),
        Index("ix_pdj_status_next", "status", "next_attempt_at"),
        Index("ix_pdj_status_lease", "status", "lease_expires_at"),
        Index("ix_pdj_pipeline_status", "pipeline_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    batch_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("telemetry_batches.id"), nullable=False
    )
    pipeline_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("pipelines.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    claimed_by: Mapped[str | None] = mapped_column(String, nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)



def uuid_hex(value: UUID | str) -> str:
    """Canonical storage form: 32-char hex."""
    return UUID(str(value)).hex


def uuid_str(value: str) -> str:
    """Canonical API form: dashed UUID string."""
    return str(UUID(value))
