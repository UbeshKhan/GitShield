"""Runtime glue: telemetry ingestion -> CP-15 pipeline discrepancy detection.

This module is the only host-side code CP-15 needs. It keeps one
`DiscrepancyTracker` per pipeline, feeds it every ingested batch after the
frozen detection engine has run, persists feature-owned incidents through the
existing `StorageRepository`, and closes the stored incident when CP-15 reports
a recovery.

Deliberately additive: no frozen model, router, DTO or table is changed.
State is in memory (see `docs/logguard/PIPELINE_DISCREPANCY_INTERFACE.md`);
if the process restarts, the tracker starts empty and a discrepancy that is
still active opens a new incident instead of updating the previous one.
"""
from __future__ import annotations

import logging
import threading
from uuid import UUID

from sqlalchemy.orm import Session

from app.logguard.detection.discrepancy import (
    DiscrepancyThresholds,
    DiscrepancyTracker,
    PipelineDefinition,
    observation_from_batch,
    to_incident,
)
from app.logguard.detection.discrepancy.models import DiscrepancyIncident
from app.logguard.detection.discrepancy.state import EvaluationResult
from app.logguard.models.telemetry import TelemetryBatch
from app.logguard.storage.models import IncidentRow
from app.logguard.storage.repository import StorageRepository

logger = logging.getLogger(__name__)

CREATED_BY = "system:pipeline-discrepancy"
PRIORITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}

_lock = threading.Lock()
_trackers: dict[UUID, DiscrepancyTracker] = {}
_definitions: dict[UUID, PipelineDefinition] = {}


def _definition_for(pipeline_id: UUID) -> PipelineDefinition:
    definition = _definitions.get(pipeline_id)
    if definition is None:
        definition = PipelineDefinition(pipeline_id=pipeline_id)
        _definitions[pipeline_id] = definition
    return definition


def get_tracker(pipeline_id: UUID) -> DiscrepancyTracker:
    """Return the process-wide tracker for a pipeline (created on first use)."""
    with _lock:
        tracker = _trackers.get(pipeline_id)
        if tracker is None:
            from app.logguard.config import get_settings

            tracker = DiscrepancyTracker(
                _definition_for(pipeline_id),
                _thresholds_from(get_settings()),
            )
            _trackers[pipeline_id] = tracker
        return tracker


def _thresholds_from(settings) -> DiscrepancyThresholds:
    """Shared magnitude thresholds; windowed knobs keep CP-15 defaults."""
    from app.logguard.detection.thresholds import DetectionThresholds

    shared = DetectionThresholds.from_settings(settings)
    return DiscrepancyThresholds(
        loss_threshold_pct=shared.loss_threshold_pct,
        min_volume_threshold=shared.min_volume_threshold,
        absolute_missing_limit=shared.absolute_loss_limit,
        duplicate_tolerance_pct=shared.dup_threshold_pct,
    )


def reset_trackers() -> None:
    """Drop all in-memory tracker state (used by tests and app shutdown)."""
    with _lock:
        _trackers.clear()
        _definitions.clear()


class RuntimeDiscrepancyProvider:
    """Read-only provider for the CP-15 router: every live tracker."""

    def list_incidents(self) -> tuple[DiscrepancyIncident, ...]:
        with _lock:
            trackers = list(_trackers.values())
        incidents: list[DiscrepancyIncident] = []
        for tracker in trackers:
            incidents.extend(tracker.list_incidents())
        return tuple(sorted(incidents, key=lambda item: item.detected_at, reverse=True))

    def list_analyses(self):
        with _lock:
            trackers = list(_trackers.values())
        analyses = []
        for tracker in trackers:
            analyses.extend(tracker.list_analyses())
        return tuple(sorted(analyses, key=lambda item: item.source_id))


discrepancy_provider = RuntimeDiscrepancyProvider()


def track_batch(
    session: Session,
    batch: TelemetryBatch,
    pipeline_id: UUID,
) -> EvaluationResult:
    """Feed one ingested batch to CP-15 and persist what it reports.

    Called after the frozen detection engine and after CP-14's detector, each
    with its own error handling, so a failure here never blocks ingestion.
    """
    tracker = get_tracker(pipeline_id)
    tracker.record(observation_from_batch(batch, pipeline_id=pipeline_id))
    update = tracker.evaluate()

    repo = StorageRepository(session)
    for incident in update.new_incidents:
        frozen = to_incident(
            incident, batch_id=batch.batch_id, definition=_definition_for(pipeline_id)
        )
        if frozen is None:
            logger.info(
                "Discrepancy %s has no frozen evidence type; not persisted", incident.dedup_key
            )
            continue
        repo.save_incident(frozen)

    for incident in update.recovered_incidents:
        _close_incident_row(session, incident)

    for incident in update.updated_incidents:
        _reflect_update(session, incident)

    return update


def _row_for(session: Session, incident: DiscrepancyIncident) -> IncidentRow | None:
    return session.get(IncidentRow, incident.id.hex)


def _close_incident_row(session: Session, incident: DiscrepancyIncident) -> None:
    """Close the stored incident CP-15 recovered (its own dedup identity)."""
    row = _row_for(session, incident)
    if row is None or row.status == "closed":
        return
    row.status = "closed"
    session.flush()


def _reflect_update(session: Session, incident: DiscrepancyIncident) -> None:
    """Escalate the stored priority; never downgrade or duplicate the row."""
    row = _row_for(session, incident)
    if row is None:
        return
    if PRIORITY_RANK.get(incident.priority, 0) > PRIORITY_RANK.get(row.priority, 0):
        row.priority = incident.priority
        session.flush()
