"""Durable state for pipeline discrepancy detection (CP-16.2).

CP-15's tracker is pure in memory. This store makes it restart-safe without
changing any frozen table:

* ``pipeline_discrepancy_windows`` keeps one merged sample per
  (pipeline, source, window). The unique constraint makes a duplicate batch an
  update, never a second window.
* ``pipeline_discrepancy_incidents`` keeps the tracker state per dedup key,
  including the frozen incident row that shows it. An open incident is
  restored with the same identity, so a restart never opens a duplicate.

The store only flushes; the caller owns the transaction. `track_batch` wraps
its writes in a savepoint, so a store failure never rolls back the telemetry
batch that was already ingested.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.logguard.detection.discrepancy.models import (
    DiscrepancyIncident,
    WindowObservation,
)
from app.logguard.storage.models import (
    DiscrepancyIncidentStateRow,
    DiscrepancyPipelineStateRow,
    DiscrepancyWindowRow,
    utcnow,
    uuid_hex,
)


def _naive(value: datetime) -> datetime:
    """Storage convention: naive UTC."""
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _aware(value: datetime) -> datetime:
    """Read back as aware UTC (the CP-15 engine works in aware UTC)."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class DiscrepancyStore:
    """Persist and load CP-15 window and incident state."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # -- windows -----------------------------------------------------------
    def load_windows(self, pipeline_id: UUID) -> list[WindowObservation]:
        rows = self._session.scalars(
            select(DiscrepancyWindowRow)
            .where(DiscrepancyWindowRow.pipeline_id == uuid_hex(pipeline_id))
            .order_by(DiscrepancyWindowRow.window_start)
        ).all()
        return [self._to_observation(row) for row in rows]

    def save_window(self, observation: WindowObservation) -> DiscrepancyWindowRow:
        """Insert or merge one window (idempotent for a re-delivered batch)."""
        row = self._session.scalars(
            select(DiscrepancyWindowRow).where(
                DiscrepancyWindowRow.pipeline_id == uuid_hex(observation.pipeline_id),
                DiscrepancyWindowRow.source_id == observation.source_id,
                DiscrepancyWindowRow.window_start == _naive(observation.window_start),
            )
        ).first()
        if row is None:
            row = DiscrepancyWindowRow(
                pipeline_id=uuid_hex(observation.pipeline_id),
                source_id=observation.source_id,
                window_start=_naive(observation.window_start),
                window_end=_naive(observation.window_end),
                counts=dict(observation.counts),
                received_at=None
                if observation.received_at is None
                else _naive(observation.received_at),
                is_final=observation.is_final,
            )
            self._session.add(row)
        else:
            merged = dict(row.counts or {})
            for key, value in observation.counts.items():
                merged[key] = max(int(merged.get(key, 0)), int(value))
            row.counts = merged
            row.window_end = max(row.window_end, _naive(observation.window_end))
            if observation.received_at is not None:
                received = _naive(observation.received_at)
                row.received_at = (
                    received if row.received_at is None else max(row.received_at, received)
                )
            row.is_final = bool(row.is_final and observation.is_final)
            row.updated_at = utcnow()
        self._session.flush()
        return row

    def delete_windows(
        self, pipeline_id: UUID, keys: Iterable[tuple[str, datetime]]
    ) -> int:
        """Delete retained-excess windows; returns the number of rows removed."""
        removed = 0
        for source_id, window_start in keys:
            result = self._session.execute(
                delete(DiscrepancyWindowRow).where(
                    DiscrepancyWindowRow.pipeline_id == uuid_hex(pipeline_id),
                    DiscrepancyWindowRow.source_id == source_id,
                    DiscrepancyWindowRow.window_start == _naive(window_start),
                )
            )
            removed += result.rowcount or 0
        self._session.flush()
        return removed

    def count_windows(self, pipeline_id: UUID, source_id: str | None = None) -> int:
        query = select(DiscrepancyWindowRow).where(
            DiscrepancyWindowRow.pipeline_id == uuid_hex(pipeline_id)
        )
        if source_id is not None:
            query = query.where(DiscrepancyWindowRow.source_id == source_id)
        return len(self._session.scalars(query).all())

    # -- incident state ----------------------------------------------------
    def load_incidents(
        self, pipeline_id: UUID
    ) -> list[tuple[DiscrepancyIncident, str | None]]:
        rows = self._session.scalars(
            select(DiscrepancyIncidentStateRow)
            .where(DiscrepancyIncidentStateRow.pipeline_id == uuid_hex(pipeline_id))
            .order_by(DiscrepancyIncidentStateRow.detected_at)
        ).all()
        return [(self._to_incident(row), row.incident_row_id) for row in rows]

    def save_incident(
        self, incident: DiscrepancyIncident, row_id: str | None = None
    ) -> DiscrepancyIncidentStateRow:
        row = self._session.get(DiscrepancyIncidentStateRow, incident.dedup_key)
        if row is None:
            row = DiscrepancyIncidentStateRow(
                dedup_key=incident.dedup_key,
                pipeline_id=uuid_hex(incident.pipeline_id),
                source_id=incident.source_id,
                incident_id=incident.id.hex,
                from_stage=incident.from_stage,
                to_stage=incident.to_stage,
                first_discrepancy_stage=incident.first_discrepancy_stage,
                state=incident.state,
                priority=incident.priority,
                status=incident.status,
                recovery_status=incident.recovery_status,
                detected_at=_naive(incident.detected_at),
                last_seen_at=_naive(incident.last_seen_at),
                recovered_at=None
                if incident.recovered_at is None
                else _naive(incident.recovered_at),
                occurrence_count=incident.occurrence_count,
                peak_discrepancy_pct=incident.peak_discrepancy_pct,
                missing_total=incident.missing_total,
                expected_total=incident.expected_total,
                persistent=incident.persistent,
                sudden=incident.sudden,
                location_certain=incident.location_certain,
                confidence=incident.confidence,
                revision=incident.revision,
            )
            self._session.add(row)
        else:
            # Keep the original tracker identity across a restart: a new
            # tracker object reattaches to the row that is already open.
            row.status = incident.status
            row.state = incident.state
            row.priority = incident.priority
            row.recovery_status = incident.recovery_status
            row.last_seen_at = _naive(incident.last_seen_at)
            row.recovered_at = (
                None if incident.recovered_at is None else _naive(incident.recovered_at)
            )
            row.occurrence_count = max(row.occurrence_count, incident.occurrence_count)
            row.peak_discrepancy_pct = max(
                row.peak_discrepancy_pct, incident.peak_discrepancy_pct
            )
            row.missing_total = max(row.missing_total, incident.missing_total)
            row.expected_total = incident.expected_total
            row.persistent = bool(row.persistent or incident.persistent)
            row.sudden = bool(row.sudden or incident.sudden)
            row.location_certain = incident.location_certain
            row.confidence = max(row.confidence, incident.confidence)
            row.first_discrepancy_stage = incident.first_discrepancy_stage
            row.revision = max(row.revision, incident.revision)
            row.updated_at = utcnow()
        if row_id is not None:
            row.incident_row_id = row_id
        self._session.flush()
        return row

    def incident_row_id(self, dedup_key: str) -> str | None:
        row = self._session.get(DiscrepancyIncidentStateRow, dedup_key)
        return None if row is None else row.incident_row_id

    # -- coordination ------------------------------------------------------
    def version(self, pipeline_id: UUID) -> int:
        """Durable state version of a pipeline (0 before the first write)."""
        row = self._session.get(DiscrepancyPipelineStateRow, uuid_hex(pipeline_id))
        return 0 if row is None else int(row.version)

    def versions(self) -> dict[str, int]:
        """Every pipeline that has durable state, with its version."""
        rows = self._session.execute(
            select(
                DiscrepancyPipelineStateRow.pipeline_id,
                DiscrepancyPipelineStateRow.version,
            )
        ).all()
        return {row[0]: int(row[1]) for row in rows}

    def bump_version(self, pipeline_id: UUID) -> int:
        """Advance the pipeline version; called inside the locked transaction.

        The read-modify-write is safe because the caller holds the cross-process
        write lock (see ``coordination.py``).
        """
        key = uuid_hex(pipeline_id)
        row = self._session.get(DiscrepancyPipelineStateRow, key)
        if row is None:
            row = DiscrepancyPipelineStateRow(pipeline_id=key, version=1)
            self._session.add(row)
        else:
            row.version = int(row.version) + 1
            row.updated_at = utcnow()
        self._session.flush()
        return int(row.version)

    def prune_incidents(self, before: datetime) -> int:
        """Delete closed state rows not seen since ``before`` (open rows stay)."""
        result = self._session.execute(
            delete(DiscrepancyIncidentStateRow).where(
                DiscrepancyIncidentStateRow.status != "open",
                DiscrepancyIncidentStateRow.last_seen_at < _naive(before),
            )
        )
        self._session.flush()
        return result.rowcount or 0

    # -- conversions -------------------------------------------------------
    def _to_observation(self, row: DiscrepancyWindowRow) -> WindowObservation:
        return WindowObservation(
            pipeline_id=UUID(row.pipeline_id),
            source_id=row.source_id,
            window_start=_aware(row.window_start),
            window_end=_aware(row.window_end),
            counts={str(key): int(value) for key, value in (row.counts or {}).items()},
            received_at=None if row.received_at is None else _aware(row.received_at),
            is_final=bool(row.is_final),
        )

    def _to_incident(self, row: DiscrepancyIncidentStateRow) -> DiscrepancyIncident:
        return DiscrepancyIncident(
            id=UUID(row.incident_id),
            dedup_key=row.dedup_key,
            pipeline_id=UUID(row.pipeline_id),
            source_id=row.source_id,
            from_stage=row.from_stage,
            to_stage=row.to_stage,
            first_discrepancy_stage=row.first_discrepancy_stage,
            state="confirmed" if row.state == "confirmed" else "suspected",
            priority=row.priority,
            status="recovered" if row.status == "recovered" else "open",
            detected_at=_aware(row.detected_at),
            last_seen_at=_aware(row.last_seen_at),
            recovered_at=None if row.recovered_at is None else _aware(row.recovered_at),
            occurrence_count=row.occurrence_count,
            peak_discrepancy_pct=row.peak_discrepancy_pct,
            missing_total=row.missing_total,
            expected_total=row.expected_total,
            persistent=row.persistent,
            sudden=row.sudden,
            location_certain=row.location_certain,
            confidence=row.confidence,
            recovery_status=row.recovery_status,
            revision=row.revision,
        )


def load_pipeline_ids(session: Session) -> Sequence[str]:
    """Pipeline ids that have durable discrepancy state (for warm start)."""
    return list(
        session.scalars(select(DiscrepancyWindowRow.pipeline_id).distinct()).all()
    )
