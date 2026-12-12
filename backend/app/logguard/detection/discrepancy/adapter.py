"""Adapters between CP-15 types and the frozen LogGuard contract (CP-15).

The frozen models (`DetectionEvidence`, `Incident`) are NOT modified. This
module maps CP-15 evidence onto them so the existing persistence layer
(`StorageRepository.save_incident`) can store discrepancy incidents without a
schema change.

Two CP-15 evidence kinds have no faithful member in the frozen 10-value
taxonomy — ``insufficient_telemetry`` and ``recovery``. They are deliberately
not mapped: fabricating a loss type for them would misreport an incident.
They stay in the CP-15 view/store. See the interface doc.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

from app.logguard.detection.discrepancy.models import (
    ACCOUNTING_KEYS,
    DEFAULT_STAGE_ORDER,
    DiscrepancyEvidence,
    DiscrepancyIncident,
    PipelineDefinition,
    WindowObservation,
)
from app.logguard.models.detection import DetectionEvidence
from app.logguard.models.incident import Incident
from app.logguard.models.telemetry import TelemetryBatch

CREATED_BY = "system:pipeline-discrepancy"

#: CP-15 evidence kind -> frozen evidence type (None = not representable).
_COUNT_KINDS = frozenset({"stage_count_gap", "persistent_discrepancy", "sudden_divergence"})


def _count_key_stage_index(stage: str, definition: PipelineDefinition) -> int:
    try:
        return definition.stages.index(stage)
    except ValueError:
        return len(definition.stages) - 1


def frozen_evidence_type(
    evidence: DiscrepancyEvidence, definition: PipelineDefinition | None = None
) -> str | None:
    """Map one CP-15 evidence unit to a frozen evidence type, or None."""
    definition = definition or PipelineDefinition(pipeline_id=UUID(int=0))
    kind = evidence.kind
    if kind in _COUNT_KINDS:
        stage = str(evidence.metrics.get("stage") or "")
        index = _count_key_stage_index(stage, definition)
        if index <= 0:
            return "collection_loss"
        if index == 1:
            return "transmission_loss"
        return "processing_loss"
    if kind in ("pending_in_flight", "late_arrival"):
        return "processing_delay"
    if kind == "duplicate_or_retry":
        return "duplicate_inflation"
    if kind == "intentional_filtering":
        return "intentional_filtering"
    if kind == "dead_letter":
        return "dead_letter"
    return None


def to_detection_evidence(
    evidence: DiscrepancyEvidence,
    incident_id: UUID,
    *,
    definition: PipelineDefinition | None = None,
    source_id: str | None = None,
    dedup_key: str | None = None,
) -> DetectionEvidence | None:
    """Convert CP-15 evidence into a frozen `DetectionEvidence` (or None).

    Discrepancy-specific numbers live in `metrics` (unstructured by contract,
    matrix A15): existing consumers keep working, new consumers can read the
    window and confidence fields.
    """
    frozen_type = frozen_evidence_type(evidence, definition)
    if frozen_type is None:
        return None
    metrics: dict[str, Any] = {
        "discrepancy_evidence_kind": evidence.kind,
        "state": evidence.metrics.get("state", "suspected"),
        **dict(evidence.metrics),
    }
    if source_id:
        metrics.setdefault("source_id", source_id)
    if dedup_key:
        metrics.setdefault("dedup_key", dedup_key)
    return DetectionEvidence(
        id=evidence.id,
        incident_id=incident_id,
        type=frozen_type,  # type: ignore[arg-type]
        description=evidence.description,
        metrics=metrics,
        timestamp=evidence.timestamp,
    )


def to_incident(
    incident: DiscrepancyIncident,
    *,
    batch_id: UUID,
    definition: PipelineDefinition | None = None,
) -> Incident | None:
    """Project a CP-15 incident onto the frozen `Incident` model.

    The frozen model requires `batch_id` and at least one evidence item, so the
    caller must supply the batch that opened the window. Returns None when no
    evidence can be expressed in the frozen taxonomy.
    """
    converted = [
        item
        for item in (
            to_detection_evidence(
                evidence,
                incident.id,
                definition=definition,
                source_id=incident.source_id,
                dedup_key=incident.dedup_key,
            )
            for evidence in incident.evidence
        )
        if item is not None
    ]
    if not converted:
        return None
    return Incident(
        id=incident.id,
        pipeline_id=incident.pipeline_id,
        batch_id=batch_id,
        detected_at=incident.detected_at,
        status="open" if incident.status == "open" else "closed",
        evidence=converted,
        explanation=None,
        priority=incident.priority,
        created_by=CREATED_BY,
    )


def window_observation_from_batch(
    batch: TelemetryBatch,
    *,
    pipeline_id: UUID,
) -> WindowObservation:
    """Build a window observation from an ingested telemetry batch.

    Uses `metadata.stage_counts` (authoritative, matrix §2.5). When absent it
    derives counts from the events with the normalizer's rule, then adds no
    numbers of its own.

    Without window metadata, one batch is one window: `window_start` and
    `window_end` both become `batch.ingestion_time`, so every batch is compared
    on its own. Set `metadata.window_start` / `metadata.window_end` to group
    batches (for example Vector batches) into one observation window.

    Optional metadata keys honoured here:
    ``window_start`` / ``window_end`` (ISO 8601), ``window_final`` (bool),
    ``received_at`` (ISO 8601).
    """
    metadata: Mapping[str, Any] = batch.metadata or {}
    counts = metadata.get("stage_counts")
    if not isinstance(counts, dict) or not counts:
        from app.logguard.ingestion.normalizer import compute_stage_counts

        counts = compute_stage_counts(
            batch.events, pending_count=int(metadata.get("pending_count", 0) or 0)
        )
    stage_counts = {str(key): int(value) for key, value in counts.items()}

    window_end = _parse_dt(metadata.get("window_end")) or batch.ingestion_time
    window_start = _parse_dt(metadata.get("window_start")) or window_end
    received_at = _parse_dt(metadata.get("received_at"))

    return WindowObservation(
        pipeline_id=pipeline_id,
        source_id=batch.source_id,
        window_start=window_start,
        window_end=window_end,
        counts=stage_counts,
        received_at=received_at,
        is_final=bool(metadata.get("window_final", True)),
    )


def _parse_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def accounting_keys() -> tuple[str, ...]:
    """Expose the accounted tally keys (documentation aid for adapters)."""
    return ACCOUNTING_KEYS


def default_pipeline_definition(pipeline_id: UUID) -> PipelineDefinition:
    return PipelineDefinition(pipeline_id=pipeline_id, stages=DEFAULT_STAGE_ORDER)
