"""Normalizer (Person 1).

Converts raw simulator/Vector-shaped payloads into the frozen
`TelemetryEvent` / `TelemetryBatch` models and derives the authoritative
`metadata.stage_counts` (matrix §2.5, §3 fixtures).

Stage-count convention (matrix §2.5): `generated` is the expected count
entering the first stage; per-stage counts are the number of events emitted
at that stage. `filtered` / `dead_letter` / `pending` are batch-level
tallies carried in metadata (pending is never an event status, matrix A4).
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from pydantic import ValidationError

from app.logguard.models.telemetry import TelemetryBatch, TelemetryEvent

# Stage name -> stage_counts key, in pipeline order.
STAGE_COUNT_KEYS: dict[str, str] = {
    "collector": "collected",
    "transmitter": "transmitted",
    "processor": "processed",
    "storage": "stored",
}


class NormalizationError(ValueError):
    """Raised when a raw payload cannot be normalized into frozen models."""


def normalize_events(raw_events: list[dict[str, Any]]) -> list[TelemetryEvent]:
    """Validate raw event dicts into TelemetryEvent models (CP-1 contracts)."""
    events: list[TelemetryEvent] = []
    for idx, raw in enumerate(raw_events):
        try:
            events.append(TelemetryEvent.model_validate(raw))
        except ValidationError as exc:
            raise NormalizationError(f"Invalid event at index {idx}: {exc.errors()[0]['msg']}") from exc
    return events


def compute_stage_counts(
    events: list[TelemetryEvent],
    *,
    generated: int | None = None,
    pending_count: int = 0,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build authoritative stage_counts from normalized events.

    `generated` defaults to the first stage's event count (the expected
    count entering the pipeline, matrix §2.5). Filtered/dead-letter tallies
    come from event statuses; pending comes from metadata (A4).
    """
    per_stage = Counter(event.stage for event in events)
    counts: dict[str, Any] = {
        "generated": generated if generated is not None else per_stage.get("collector", len(events)),
        "filtered": sum(1 for e in events if e.status == "filtered"),
        "dead_letter": sum(1 for e in events if e.status == "dead_letter"),
        "pending": pending_count,
    }
    for stage, key in STAGE_COUNT_KEYS.items():
        counts[key] = per_stage.get(stage, 0)
    if extra_metadata:
        counts.update(extra_metadata)
    return counts


def normalize_batch(raw: dict[str, Any]) -> TelemetryBatch:
    """Validate a raw batch payload and attach authoritative stage_counts.

    If the payload already carries `metadata.stage_counts` (simulator
    fixtures, matrix §3), it is preserved verbatim — those counts are the
    contract. Otherwise counts are derived from the events.
    """
    try:
        batch = TelemetryBatch.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        loc = ".".join(str(p) for p in first["loc"])
        raise NormalizationError(f"Invalid telemetry batch ({loc}): {first['msg']}") from exc

    metadata = dict(batch.metadata or {})
    if "stage_counts" not in metadata:
        generated = metadata.get("generated")
        pending = int(metadata.get("pending_count", 0) or 0)
        metadata["stage_counts"] = compute_stage_counts(
            batch.events, generated=generated, pending_count=pending
        )
        batch = batch.model_copy(update={"metadata": metadata})
    return batch
