"""Ingestion service (Person 1).

Persists normalized telemetry batches. Duplicate `batch_id` submissions are
rejected with `DuplicateBatchError` (API layer maps to 409, matrix A13).
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from app.logguard.ingestion.normalizer import normalize_batch
from app.logguard.models.telemetry import TelemetryBatch
from app.logguard.storage.repository import StorageRepository


class DuplicateBatchError(ValueError):
    """Raised when a batch_id has already been ingested."""


class IngestionService:
    def __init__(self, session: Session) -> None:
        self._repo = StorageRepository(session)

    def ingest_batch(self, batch: TelemetryBatch) -> int:
        """Persist a validated batch; returns the stored event count."""
        if self._repo.batch_exists(batch.batch_id):
            raise DuplicateBatchError(f"Telemetry batch {batch.batch_id} already exists")
        self._repo.save_batch(batch)
        return len(batch.events)

    def ingest_raw(self, raw: dict) -> tuple[UUID, int]:
        """Normalize a raw payload then persist. Returns (batch_id, count)."""
        batch = normalize_batch(raw)
        count = self.ingest_batch(batch)
        return batch.batch_id, count
