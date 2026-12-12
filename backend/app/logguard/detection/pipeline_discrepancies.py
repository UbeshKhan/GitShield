"""Runtime glue: telemetry ingestion -> CP-15 pipeline discrepancy detection.

CP-16.3.1 adds a durable outbox/job for CP-15 processing. The telemetry batch
is committed first; a discrepancy job row is created in the SAME transaction as
the batch so a committed batch always has a durable pending record. Workers
drain jobs with leases (at-least-once). Processing is idempotent because window
merge is max-merge and incident dedup uses stable dedup keys.
"""
from __future__ import annotations

import logging
import os
import threading
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.logguard.detection.discrepancy import (
    DiscrepancyThresholds,
    DiscrepancyTracker,
    PipelineDefinition,
    to_incident,
)
from app.logguard.detection.discrepancy.adapter import window_observation_from_batch
from app.logguard.detection.discrepancy.coordination import pipeline_write_transaction
from app.logguard.detection.discrepancy.jobs import DiscrepancyJobStore
from app.logguard.detection.discrepancy.models import DiscrepancyIncident
from app.logguard.detection.discrepancy.state import EvaluationResult, RetentionPolicy
from app.logguard.detection.discrepancy.store import DiscrepancyStore, load_pipeline_ids
from app.logguard.models.telemetry import TelemetryBatch
from app.logguard.storage.models import IncidentRow, TelemetryBatchRow, utcnow
from app.logguard.storage.repository import StorageRepository

logger = logging.getLogger(__name__)

CREATED_BY = "system:pipeline-discrepancy"
PRIORITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}

_lock = threading.Lock()
_trackers: dict[UUID, DiscrepancyTracker] = {}
_definitions: dict[UUID, PipelineDefinition] = {}
_versions: dict[UUID, int] = {}
_tracker_db: dict[UUID, str] = {}
_row_ids: dict[str, str] = {}


def _worker_id() -> str:
    return f"{os.getpid()}:{threading.get_ident()}"


def _db_key(session: Session) -> str:
    try:
        bind = session.get_bind()
        url = getattr(bind, "url", None)
        if url is None:
            url = getattr(getattr(bind, "engine", None), "url", None)
        return str(url)
    except Exception:  # pragma: no cover - defensive
        return "unknown"


def _definition_for(pipeline_id: UUID) -> PipelineDefinition:
    definition = _definitions.get(pipeline_id)
    if definition is None:
        definition = PipelineDefinition(pipeline_id=pipeline_id)
        _definitions[pipeline_id] = definition
    return definition


def _retention_from(settings) -> RetentionPolicy:
    return RetentionPolicy(
        max_windows_per_source=max(1, int(settings.discrepancy_max_windows_per_source)),
        max_age_seconds=max(1, int(float(settings.discrepancy_window_retention_hours) * 3600)),
    )


def _thresholds_from(settings) -> DiscrepancyThresholds:
    from app.logguard.detection.thresholds import DetectionThresholds

    shared = DetectionThresholds.from_settings(settings)
    return DiscrepancyThresholds(
        loss_threshold_pct=shared.loss_threshold_pct,
        min_volume_threshold=shared.min_volume_threshold,
        absolute_missing_limit=shared.absolute_loss_limit,
        duplicate_tolerance_pct=shared.dup_threshold_pct,
    )


def _new_tracker(pipeline_id: UUID) -> DiscrepancyTracker:
    from app.logguard.config import get_settings

    settings = get_settings()
    return DiscrepancyTracker(_definition_for(pipeline_id), _thresholds_from(settings), retention=_retention_from(settings))


def _hydrate(tracker: DiscrepancyTracker, session: Session, pipeline_id: UUID, version: int | None = None) -> None:
    store = DiscrepancyStore(session)
    windows = store.load_windows(pipeline_id)
    if windows:
        tracker.hydrate(windows)
    for incident, row_id in store.load_incidents(pipeline_id):
        tracker.restore_incidents((incident,))
        if row_id:
            _row_ids[incident.dedup_key] = row_id
    tracker.reanalyze()
    _versions[pipeline_id] = store.version(pipeline_id) if version is None else version


def get_tracker(session: Session, pipeline_id: UUID) -> DiscrepancyTracker:
    db_key = _db_key(session)
    with _lock:
        tracked_by = _tracker_db.get(pipeline_id)
    if tracked_by is not None and tracked_by != db_key:
        _drop_tracker(pipeline_id)
    else:
        with _lock:
            tracker = _trackers.get(pipeline_id)
            known = _versions.get(pipeline_id)
        if tracker is not None:
            if known == DiscrepancyStore(session).version(pipeline_id):
                return tracker
            _drop_tracker(pipeline_id)
    with _lock:
        tracker = _trackers.get(pipeline_id)
        if tracker is not None:
            return tracker
        store = DiscrepancyStore(session)
        tracker = _new_tracker(pipeline_id)
        _hydrate(tracker, session, pipeline_id, version=store.version(pipeline_id))
        _trackers[pipeline_id] = tracker
        _tracker_db[pipeline_id] = db_key
        return tracker


def _drop_tracker(pipeline_id: UUID) -> None:
    with _lock:
        tracker = _trackers.pop(pipeline_id, None)
        _definitions.pop(pipeline_id, None)
        _versions.pop(pipeline_id, None)
        _tracker_db.pop(pipeline_id, None)
    if tracker is not None:
        for incident in tracker.list_incidents():
            _row_ids.pop(incident.dedup_key, None)


def reset_trackers() -> None:
    with _lock:
        _trackers.clear()
        _definitions.clear()
        _versions.clear()
        _tracker_db.clear()
        _row_ids.clear()


def warm_trackers(session: Session) -> int:
    pipeline_ids = load_pipeline_ids(session)
    for pipeline_id in pipeline_ids:
        get_tracker(session, UUID(pipeline_id))
    return len(pipeline_ids)


def sync_trackers(session: Session) -> int:
    durable = DiscrepancyStore(session).versions()
    with _lock:
        known = dict(_versions)
    rebuilt = 0
    for pipeline_hex, version in durable.items():
        pipeline_id = UUID(pipeline_hex)
        if known.get(pipeline_id) == version:
            continue
        _drop_tracker(pipeline_id)
        get_tracker(session, pipeline_id)
        rebuilt += 1
    return rebuilt


class RuntimeDiscrepancyProvider:
    def refresh(self, session: Session) -> None:
        try:
            sync_trackers(session)
        except Exception:
            logger.warning("Could not refresh discrepancy trackers", exc_info=True)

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


def _row_to_batch(row: TelemetryBatchRow) -> TelemetryBatch:
    from datetime import UTC
    from datetime import datetime as _dt
    from uuid import UUID as _UUID

    from app.logguard.models.telemetry import TelemetryEvent as _TE

    def _aware(v):
        if isinstance(v, _dt):
            return v if v.tzinfo is not None else v.replace(tzinfo=UTC)
        return v

    events = []
    for e in (row.events or []):
        events.append(_TE(
            event_id=_UUID(e.id),
            stage=e.stage,
            timestamp=_aware(e.timestamp),
            payload=e.payload or {},
            status=e.status,
            error=e.error,
        ))
    return TelemetryBatch(
        batch_id=_UUID(row.id),
        ingestion_time=_aware(row.ingestion_time),
        source=row.source,
        source_id=row.source_id,
        events=events,
        metadata=row.batch_metadata or {},
    )


def enqueue_discrepancy_job(session: Session, batch_id: UUID, pipeline_id: UUID) -> None:
    from app.logguard.config import get_settings

    settings = get_settings()
    DiscrepancyJobStore(session).enqueue_if_missing(
        batch_id=batch_id,
        pipeline_id=pipeline_id,
        max_attempts=max(1, int(settings.discrepancy_job_max_attempts)),
    )


def _apply_observation(session: Session, batch: TelemetryBatch, pipeline_id: UUID) -> EvaluationResult:
    """Apply one batch under pipeline coordination. Caller owns session/tx."""
    from app.logguard.config import get_settings

    settings = get_settings()
    observation = window_observation_from_batch(batch, pipeline_id=pipeline_id)
    batch_id = batch.batch_id
    with pipeline_write_transaction(session, pipeline_id) as db:
        tracker = get_tracker(db, pipeline_id)
        store = DiscrepancyStore(db)
        tracker.record(observation)
        merged = tracker.observation_for(observation.source_id, observation.window_start)
        if merged is not None:
            store.save_window(merged)
        update = tracker.evaluate()
        _persist_incidents(db, store, batch_id, pipeline_id, update)
        pruned = tracker.take_pruned()
        if pruned:
            store.delete_windows(pipeline_id, pruned)
        for incident in (update.new_incidents + update.updated_incidents + update.recovered_incidents):
            store.save_incident(incident, _row_ids.get(incident.dedup_key))
        store.prune_incidents(utcnow() - timedelta(days=float(settings.discrepancy_state_retention_days)))
        version = store.bump_version(pipeline_id)
    with _lock:
        _versions[pipeline_id] = version
    return update


def _process_claimed_job(factory: sessionmaker[Session], job, *, worker_id: str) -> bool:
    from app.logguard.config import get_settings

    settings = get_settings()
    try:
        with factory() as session:
            row = session.get(TelemetryBatchRow, job.batch_id)
            if row is None:
                DiscrepancyJobStore(session).mark_failed_terminal(
                    job.id, error="telemetry batch not found", worker_id=worker_id
                )
                session.commit()
                return False
            batch = _row_to_batch(row)
            pipeline_id = UUID(job.pipeline_id)
            _apply_observation(session, batch, pipeline_id)
            DiscrepancyJobStore(session).mark_completed(job.id, worker_id=worker_id)
            session.commit()
            return True
    except (OperationalError, IntegrityError) as exc:
        logger.info("Discrepancy job %s transient failure: %s", job.id, exc)
        _drop_tracker(UUID(job.pipeline_id))
        try:
            with factory() as session:
                store = DiscrepancyJobStore(session)
                current = store.get(job.id)
                if current is None:
                    session.commit()
                    return False
                attempt = int(current.attempts or 0)
                max_attempts = int(current.max_attempts or 1)
                delay = min(
                    float(settings.discrepancy_job_retry_max_delay_seconds),
                    float(settings.discrepancy_job_retry_delay_seconds) * (2 ** max(0, attempt - 1)),
                )
                if attempt >= max_attempts:
                    store.mark_failed_terminal(job.id, error=str(exc), worker_id=worker_id)
                else:
                    store.mark_retry(job.id, error=str(exc), delay_seconds=delay, worker_id=worker_id)
                session.commit()
        except Exception:
            logger.warning("Could not record discrepancy job retry state", exc_info=True)
        return False
    except Exception as exc:
        logger.warning("Discrepancy job %s failed", job.id, exc_info=True)
        _drop_tracker(UUID(job.pipeline_id))
        try:
            with factory() as session:
                store = DiscrepancyJobStore(session)
                current = store.get(job.id)
                if current is None:
                    session.commit()
                    return False
                if int(current.attempts or 0) >= int(current.max_attempts or 1):
                    store.mark_failed_terminal(job.id, error=str(exc), worker_id=worker_id)
                else:
                    delay = min(
                        float(settings.discrepancy_job_retry_max_delay_seconds),
                        float(settings.discrepancy_job_retry_delay_seconds),
                    )
                    store.mark_retry(job.id, error=str(exc), delay_seconds=delay, worker_id=worker_id)
                session.commit()
        except Exception:
            logger.warning("Could not record discrepancy job failure", exc_info=True)
        return False


def drain_discrepancy_jobs(bind, *, limit: int | None = None) -> dict[str, int]:
    from app.logguard.config import get_settings

    settings = get_settings()
    max_jobs = int(settings.discrepancy_job_drain_limit if limit is None else limit)
    if max_jobs <= 0:
        return {"claimed": 0, "completed": 0, "failed": 0}
    factory = sessionmaker(bind=bind, autoflush=False, expire_on_commit=False, future=True)
    stats = {"claimed": 0, "completed": 0, "failed": 0}
    worker = _worker_id()
    for _ in range(max_jobs):
        try:
            with factory() as session:
                job = DiscrepancyJobStore(session).claim_next(
                    worker_id=worker,
                    lease_seconds=float(settings.discrepancy_job_lease_seconds),
                )
                session.commit()
        except (OperationalError, IntegrityError):
            break
        if job is None:
            break
        stats["claimed"] += 1
        ok = _process_claimed_job(factory, job, worker_id=worker)
        if ok:
            stats["completed"] += 1
        else:
            stats["failed"] += 1
    return stats


def track_batch(session: Session, batch: TelemetryBatch, pipeline_id: UUID) -> EvaluationResult | None:
    """Compatibility wrapper (CP-16.3.1).

    Old callers expected this to commit and process synchronously. We keep that
    shape: enqueue in current tx, commit so the batch+job are durable, then
    drain via separate sessions. Lock contention is handled by durable retry
    (no exception to caller unless drain infrastructure itself is broken).
    """
    enqueue_discrepancy_job(session, batch.batch_id, pipeline_id)
    session.commit()
    bind = session.get_bind()
    drain_discrepancy_jobs(bind, limit=10)
    return None


def _persist_incidents(session: Session, store: DiscrepancyStore, batch_id: UUID, pipeline_id: UUID, update: EvaluationResult) -> None:
    repo = StorageRepository(session)
    for incident in update.new_incidents:
        existing = _existing_open_row(session, incident.dedup_key)
        if existing is None and store.incident_row_id(incident.dedup_key):
            existing = session.get(IncidentRow, store.incident_row_id(incident.dedup_key))
            if existing is not None and existing.status != "open":
                existing = None
        if existing is not None:
            _row_ids[incident.dedup_key] = existing.id
            _escalate(session, existing, incident.priority)
            continue
        frozen = to_incident(incident, batch_id=batch_id, definition=_definition_for(pipeline_id))
        if frozen is None:
            logger.info("Discrepancy %s has no frozen evidence type; not persisted", incident.dedup_key)
            continue
        repo.save_incident(frozen)
        _row_ids[incident.dedup_key] = incident.id.hex
    for incident in update.recovered_incidents:
        _close_incident_row(session, incident)
    for incident in update.updated_incidents:
        _reflect_update(session, incident)


def _existing_open_row(session: Session, dedup_key: str) -> IncidentRow | None:
    rows = session.scalars(
        select(IncidentRow).options(selectinload(IncidentRow.evidence)).where(IncidentRow.created_by == CREATED_BY, IncidentRow.status == "open")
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
    row = _existing_open_row(session, incident.dedup_key)
    if row is not None:
        _row_ids[incident.dedup_key] = row.id
    return row


def _close_incident_row(session: Session, incident: DiscrepancyIncident) -> None:
    row = _row_for(session, incident)
    if row is None or row.status == "closed":
        return
    row.status = "closed"
    session.flush()


def _reflect_update(session: Session, incident: DiscrepancyIncident) -> None:
    row = _row_for(session, incident)
    if row is None:
        return
    _escalate(session, row, incident.priority)


def _escalate(session: Session, row: IncidentRow, priority: str) -> None:
    if PRIORITY_RANK.get(priority, 0) > PRIORITY_RANK.get(row.priority, 0):
        row.priority = priority
        session.flush()
