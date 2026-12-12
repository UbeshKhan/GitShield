"""Ingestion package (Person 1).

Accepts `TelemetryBatch` payloads (simulator or Vector), normalizes them into
the frozen models, persists them via the storage repository, and computes the
authoritative `metadata.stage_counts` used by detection (matrix §2.5).
"""
from app.logguard.ingestion.ingestion import IngestionService
from app.logguard.ingestion.normalizer import normalize_batch, normalize_events

__all__ = ["IngestionService", "normalize_batch", "normalize_events"]
