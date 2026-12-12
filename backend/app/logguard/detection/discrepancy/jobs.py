"""Durable outbox jobs for CP-15 discrepancy processing (CP-16.3.1).

The job row is created in the same transaction as the ingested telemetry batch.
Workers claim jobs with a lease so crashes/lock timeouts never strand a batch.
Processing is at-least-once; CP-15 state application is idempotent.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.logguard.storage.models import (
    DiscrepancyProcessingJobRow,
    TelemetryBatchRow,
    utcnow,
    uuid_hex,
)

STATUS_PENDING = "pending"
STATUS_PROCESSING = "processing"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"


@dataclass(frozen=True)
class ClaimedJob:
    id: str
    batch_id: str
    pipeline_id: str
    attempts: int
    max_attempts: int


class DiscrepancyJobStore:
    def __init__(self, session: Session) -> None:
        self._session = session

    def enqueue(self, *, batch_id: UUID, pipeline_id: UUID, max_attempts: int) -> DiscrepancyProcessingJobRow:
        """Insert a pending job if absent. Must run in the telemetry tx."""
        existing = self._session.scalars(
            select(DiscrepancyProcessingJobRow).where(
                DiscrepancyProcessingJobRow.batch_id == uuid_hex(batch_id),
                DiscrepancyProcessingJobRow.pipeline_id == uuid_hex(pipeline_id),
            )
        ).first()
        if existing is not None:
            return existing
        row = DiscrepancyProcessingJobRow(
            batch_id=uuid_hex(batch_id),
            pipeline_id=uuid_hex(pipeline_id),
            status=STATUS_PENDING,
            attempts=0,
            max_attempts=max(1, int(max_attempts)),
            next_attempt_at=utcnow(),
        )
        self._session.add(row)
        try:
            self._session.flush()
        except IntegrityError:
            # Concurrent insert for same unique key: treat as existing.
            self._session.rollback()
            # Caller owns outer transaction semantics; re-raise only if not recoverable.
            # In our usage this runs inside request tx before commit, so use savepoint-safe pattern.
            raise
        return row

    def enqueue_if_missing(self, *, batch_id: UUID, pipeline_id: UUID, max_attempts: int) -> DiscrepancyProcessingJobRow | None:
        existing = self._session.scalars(
            select(DiscrepancyProcessingJobRow).where(
                DiscrepancyProcessingJobRow.batch_id == uuid_hex(batch_id),
                DiscrepancyProcessingJobRow.pipeline_id == uuid_hex(pipeline_id),
            )
        ).first()
        if existing is not None:
            return existing
        row = DiscrepancyProcessingJobRow(
            batch_id=uuid_hex(batch_id),
            pipeline_id=uuid_hex(pipeline_id),
            status=STATUS_PENDING,
            attempts=0,
            max_attempts=max(1, int(max_attempts)),
            next_attempt_at=utcnow(),
        )
        self._session.add(row)
        try:
            with self._session.begin_nested():
                self._session.flush()
        except IntegrityError:
            return self._session.scalars(
                select(DiscrepancyProcessingJobRow).where(
                    DiscrepancyProcessingJobRow.batch_id == uuid_hex(batch_id),
                    DiscrepancyProcessingJobRow.pipeline_id == uuid_hex(pipeline_id),
                )
            ).first()
        return row

    def claim_next(self, *, worker_id: str, lease_seconds: float, now: datetime | None = None) -> ClaimedJob | None:
        """Claim one eligible job. Caller must hold an appropriate transaction.

        Uses optimistic compare-and-update so two workers cannot claim the same row.
        """
        moment = now or utcnow()
        bind = self._session.get_bind()
        dialect = getattr(bind.dialect, "name", "")
        conditions = or_(
            (DiscrepancyProcessingJobRow.status == STATUS_PENDING)
            & (
                (DiscrepancyProcessingJobRow.next_attempt_at.is_(None))
                | (DiscrepancyProcessingJobRow.next_attempt_at <= moment)
            ),
            (DiscrepancyProcessingJobRow.status == STATUS_PROCESSING)
            & (DiscrepancyProcessingJobRow.lease_expires_at.is_not(None))
            & (DiscrepancyProcessingJobRow.lease_expires_at <= moment),
        )
        query = (
            select(DiscrepancyProcessingJobRow)
            .where(conditions)
            .order_by(DiscrepancyProcessingJobRow.created_at)
            .limit(1)
        )
        if dialect != "sqlite":
            query = query.with_for_update(skip_locked=True)
        row = self._session.scalars(query).first()
        if row is None:
            return None
        if row.status in (STATUS_COMPLETED, STATUS_FAILED):
            return None
        # Optimistic claim: only one worker wins when row is still eligible.
        from sqlalchemy import update
        result = self._session.execute(
            update(DiscrepancyProcessingJobRow)
            .where(
                DiscrepancyProcessingJobRow.id == row.id,
                DiscrepancyProcessingJobRow.status == row.status,
                DiscrepancyProcessingJobRow.attempts == row.attempts,
            )
            .values(
                status=STATUS_PROCESSING,
                attempts=int(row.attempts or 0) + 1,
                claimed_by=worker_id,
                claimed_at=moment,
                lease_expires_at=moment + timedelta(seconds=max(1.0, float(lease_seconds))),
                updated_at=moment,
            )
        )
        if (result.rowcount or 0) != 1:
            self._session.rollback()
            return None
        self._session.flush()
        return ClaimedJob(
            id=row.id,
            batch_id=row.batch_id,
            pipeline_id=row.pipeline_id,
            attempts=int(row.attempts or 0) + 1,
            max_attempts=row.max_attempts,
        )

    def get(self, job_id: str) -> DiscrepancyProcessingJobRow | None:
        return self._session.get(DiscrepancyProcessingJobRow, job_id)

    def mark_completed(self, job_id: str, *, worker_id: str | None = None, now: datetime | None = None) -> bool:
        row = self._session.get(DiscrepancyProcessingJobRow, job_id)
        if row is None:
            return False
        # Stale worker guard: only the active processing lease owner can complete.
        if row.status != STATUS_PROCESSING:
            return False
        if worker_id is not None and row.claimed_by != worker_id:
            return False
        moment = now or utcnow()
        row.status = STATUS_COMPLETED
        row.completed_at = moment
        row.last_error = None
        row.claimed_by = None
        row.claimed_at = None
        row.lease_expires_at = None
        row.next_attempt_at = None
        row.updated_at = moment
        self._session.flush()
        return True

    def mark_retry(self, job_id: str, *, error: str, delay_seconds: float, worker_id: str | None = None, now: datetime | None = None) -> bool:
        row = self._session.get(DiscrepancyProcessingJobRow, job_id)
        if row is None:
            return False
        # Stale worker guard.
        if row.status != STATUS_PROCESSING:
            return False
        if worker_id is not None and row.claimed_by != worker_id:
            return False
        moment = now or utcnow()
        row.last_error = str(error)[:2000]
        row.claimed_by = None
        row.claimed_at = None
        row.lease_expires_at = None
        row.updated_at = moment
        if int(row.attempts or 0) >= int(row.max_attempts or 1):
            row.status = STATUS_FAILED
            row.next_attempt_at = None
        else:
            row.status = STATUS_PENDING
            row.next_attempt_at = moment + timedelta(seconds=max(0.0, float(delay_seconds)))
        self._session.flush()
        return True

    def mark_failed_terminal(self, job_id: str, *, error: str, worker_id: str | None = None, now: datetime | None = None) -> bool:
        row = self._session.get(DiscrepancyProcessingJobRow, job_id)
        if row is None:
            return False
        if row.status not in (STATUS_PROCESSING, STATUS_PENDING):
            return False
        if worker_id is not None and row.claimed_by not in (None, worker_id):
            return False
        moment = now or utcnow()
        row.status = STATUS_FAILED
        row.last_error = str(error)[:2000]
        row.claimed_by = None
        row.claimed_at = None
        row.lease_expires_at = None
        row.next_attempt_at = None
        row.updated_at = moment
        self._session.flush()
        return True

    def load_batch(self, batch_id_hex: str) -> TelemetryBatchRow | None:
        return self._session.get(TelemetryBatchRow, batch_id_hex)

    def list_jobs(self, *, status: str | None = None) -> list[DiscrepancyProcessingJobRow]:
        query = select(DiscrepancyProcessingJobRow).order_by(DiscrepancyProcessingJobRow.created_at)
        if status is not None:
            query = query.where(DiscrepancyProcessingJobRow.status == status)
        return list(self._session.scalars(query).all())
