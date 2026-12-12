"""Runtime glue: telemetry ingestion -> CP-15 pipeline discrepancy detection.

This module is the only host-side code CP-15 needs. It keeps one
`DiscrepancyTracker` per pipeline, feeds it every ingested batch after the
frozen detection engine has run, persists feature-owned incidents through the
existing `StorageRepository`, and closes the stored incident when CP-15 reports
a recovery.

Restart safety (CP-16.2): window history and incident state live in the two
new `pipeline_discrepancy_*` tables (see `store.py`). On first use a tracker is
hydrated from the database, so after a restart it:

* resumes the same open incident (same id, same detected_at) instead of
  opening a duplicate;
* keeps its persistence counters (`occurrence_count`, `peak_discrepancy_pct`);
* continues a recovery run that was in progress;
* answers the read-only API with the stored windows before new traffic arrives.

Each ingestion writes inside a savepoint. A store failure therefore never
rolls back the telemetry batch, and the tracker is dropped so the next batch
rehydrates from the last committed state.
"""
from __future__ import annotations

import logging
import threading
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.logguard.detection.discrepancy import (
    DiscrepancyThresholds,
    DiscrepancyTracker,
    PipelineDefinition,
    observation_from_batch,
    to_incident,
)
from app.logguard.detection.discrepancy.models import DiscrepancyIncident
from app.logguard.detection.discrepancy.state import EvaluationResult, RetentionPolicy
from app.logguard.detection.discrepancy.store import DiscrepancyStore, load_pipeline_ids
from app.logguard.models.telemetry import TelemetryBatch
from app.logguard.storage.models import IncidentRow, utcnow
from app.logguard.storage.repository import StorageRepository

logger = logging.getLogger(__name__)

CREATED_BY = "system:pipeline-discrepancy"
PRIORITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}

_lock = threading.Lock()
_trackers: dict[UUID, DiscrepancyTracker] = {}
_definitions: dict[UUID, PipelineDefinition] = {}
#: dedup_key -> stored incident row id (hex). Mirrors the durable
#: `pipeline_discrepancy_incidents.incident_row_id` column.
_row_ids: dict[str, str] = {}


def _definition_for(pipeline_id: UUID) -> PipelineDefinition:
    definition = _definitions.get(pipeline_id)
    if definition is None:
        definition = PipelineDefinition(pipeline_id=pipeline_id)
        _definitions[pipeline_id] = definition
    return definition


def _retention_from(settings) -> RetentionPolicy:
    """Retention comes from settings; window seconds is the unit of age."""
    return RetentionPolicy(
        max_windows_per_source=max(1, int(settings.discrepancy_max_windows_per_source)),
        max_age_seconds=max(
            1, int(float(settings.discrepancy_window_retention_hours) * 3600)
        ),
    )


def _new_tracker(pipeline_id: UUID) -> DiscrepancyTracker:
    from app.logguard.config import get_settings

    settings = get_settings()
    return DiscrepancyTracker(
        _definition_for(pipeline_id),
        _thresholds_from(settings),
        retention=_retention_from(settings),
    )


def _hydrate(tracker: DiscrepancyTracker, session: Session, pipeline_id: UUID) -> None:
    """Load persisted windows and incident state into a fresh tracker."""
    store = DiscrepancyStore(session)
    windows = store.load_windows(pipeline_id)
    if windows:
        tracker.hydrate(windows)
    for incident, row_id in store.load_incidents(pipeline_id):
        tracker.restore_incidents((incident,))
        if row_id:
            _row_ids[incident.dedup_key] = row_id
    # Make the read-only API answer with the stored windows before new traffic
    # arrives (after a restart there is no analysis yet).
    tracker.reanalyze()


def get_tracker(session: Session, pipeline_id: UUID) -> DiscrepancyTracker:
    """Return the process-wide tracker for a pipeline, hydrated on first use."""
    with _lock:
        tracker = _trackers.get(pipeline_id)
        if tracker is not None:
            return tracker
        tracker = _new_tracker(pipeline_id)
        _hydrate(tracker, session, pipeline_id)
        _trackers[pipeline_id] = tracker
        return tracker


def _drop_tracker(pipeline_id: UUID) -> None:
    """Forget a pipeline's in-memory state so the next batch rehydrates it."""
    with _lock:
        tracker = _trackers.pop(pipeline_id, None)
        _definitions.pop(pipeline_id, None)
    if tracker is not None:
        for incident in tracker.list_incidents():
            _row_ids.pop(incident.dedup_key, None)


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
        _row_ids.clear()


def warm_trackers(session: Session) -> int:
    """Build trackers for every pipeline with durable state (app startup).

    Makes `GET /pipeline-discrepancies` answer with the stored windows right
    after a restart, before new telemetry arrives.
    """
    pipeline_ids = load_pipeline_ids(session)
    for pipeline_id in pipeline_ids:
        get_tracker(session, UUID(pipeline_id))
    return len(pipeline_ids)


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
    Writes run in a savepoint: a store error leaves the ingested batch intact
    and drops the in-memory tracker, so the next batch starts from the last
    committed state.
    """
    tracker = get_tracker(session, pipeline_id)
    store = DiscrepancyStore(session)
    try:
        with session.begin_nested():
            observation = observation_from_batch(batch, pipeline_id=pipeline_id)
            tracker.record(observation)
            merged = tracker.observation_for(
                observation.source_id, observation.window_start
            )
            if merged is not None:
                store.save_window(merged)

            update = tracker.evaluate()
            _persist_incidents(session, store, batch, pipeline_id, update)

            pruned = tracker.take_pruned()
            if pruned:
                store.delete_windows(pipeline_id, pruned)

            for incident in (
                update.new_incidents
                + update.updated_incidents
                + update.recovered_incidents
            ):
                store.save_incident(incident, _row_ids.get(incident.dedup_key))

            from app.logguard.config import get_settings

            settings = get_settings()
            store.prune_incidents(
                utcnow()
                - timedelta(days=float(settings.discrepancy_state_retention_days))
            )
    except Exception:
        _drop_tracker(pipeline_id)
        raise
    return update


def _persist_incidents(
    session: Session,
    store: DiscrepancyStore,
    batch: TelemetryBatch,
    pipeline_id: UUID,
    update: EvaluationResult,
) -> None:
    """Create, reattach, escalate and close the frozen incident rows."""
    repo = StorageRepository(session)
    for incident in update.new_incidents:
        existing = _existing_open_row(session, incident.dedup_key)
        if existing is None and store.incident_row_id(incident.dedup_key):
            existing = session.get(
                IncidentRow, store.incident_row_id(incident.dedup_key)
            )
            if existing is not None and existing.status != "open":
                existing = None
        if existing is not None:
            # Restart (or a second tracker instance): reattach to the open row
            # this feature already stored for the same dedup key.
            _row_ids[incident.dedup_key] = existing.id
            _escalate(session, existing, incident.priority)
            continue
        frozen = to_incident(
            incident, batch_id=batch.batch_id, definition=_definition_for(pipeline_id)
        )
        if frozen is None:
            logger.info(
                "Discrepancy %s has no frozen evidence type; not persisted",
                incident.dedup_key,
            )
            continue
        repo.save_incident(frozen)
        _row_ids[incident.dedup_key] = incident.id.hex

    for incident in update.recovered_incidents:
        _close_incident_row(session, incident)

    for incident in update.updated_incidents:
        _reflect_update(session, incident)


def _existing_open_row(session: Session, dedup_key: str) -> IncidentRow | None:
    """Open CP-15 incident already stored for this dedup key, if any."""
    rows = session.scalars(
        select(IncidentRow)
        .options(selectinload(IncidentRow.evidence))
        .where(IncidentRow.created_by == CREATED_BY, IncidentRow.status == "open")
    ).all()
    for row in rows:
        for evidence in row.evidence:
            if (evidence.metrics or {}).get("dedup_key") == dedup_key:
                return row
    return None


def _row_for(session: Session, incident: DiscrepancyIncident) -> IncidentRow | None:
    row_id = _row_ids.get(incident.dedup_key)
    if row_id is not None:
        row = session.get(IncidentRow, row_id)
        if row is not None:
            return row
    row = session.get(IncidentRow, incident.id.hex)
    if row is not None:
        return row
    # Legacy rows written before state was stored: find them by dedup key.
    row = _existing_open_row(session, incident.dedup_key)
    if row is not None:
        _row_ids[incident.dedup_key] = row.id
    return row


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
    _escalate(session, row, incident.priority)


def _escalate(session: Session, row: IncidentRow, priority: str) -> None:
    if PRIORITY_RANK.get(priority, 0) > PRIORITY_RANK.get(row.priority, 0):
        row.priority = priority
        session.flush()
