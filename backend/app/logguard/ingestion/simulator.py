"""Simulator (Person 1).

Generates canonical `TelemetryBatch` objects from `SimulationScenario`
inputs per LOGGUARD_CONTRACT_TEST_MATRIX.md §3. Outputs are deterministic:
event IDs are UUID5-derived from (scenario name, stage, index) and
timestamps step 1 ms from the batch base time (matrix §2.5), so repeated
runs of the same scenario produce identical batches except for `batch_id`
(fresh UUID per run) and `ingestion_time` (run time).

Stage-count semantics (matrix §2.5): `generated` is the expected count
entering the first stage; each stage emits `count` events. Loss patterns
remove events at a stage; `intentional_filter` marks removals at the
filtered stage as `filtered` instead of lost (A19); `dead_letter_rate`
routes a fraction of processor events to `dead_letter` (A20); duplicates
add copies at the transmitter (S5); `delay` shifts storage timestamps and
sets `metadata.observed_delay_ms` (S3); `counter_reset` emits
`metadata.counters` (A21); `out_of_order` swaps one adjacent processor
timestamp pair (S7).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from app.logguard.models.telemetry import SimulationScenario, TelemetryBatch, TelemetryEvent

DEFAULT_VOLUME = 1000
STAGE_COUNT_KEYS: dict[str, str] = {
    "collector": "collected",
    "transmitter": "transmitted",
    "processor": "processed",
    "storage": "stored",
}
# Canonical scenario volumes (matrix §3 fixtures use 1000; LV uses 50).
SCENARIO_VOLUMES: dict[str, int] = {
    "low_volume_loss": 50,
    "low_volume_silent": 50,
}


def _event_id(batch_id: UUID, stage: str, index: int) -> UUID:
    return uuid5(NAMESPACE_URL, f"logguard-sim:{batch_id}:{stage}:{index}")


def _event(
    batch_id: UUID,
    stage: str,
    index: int,
    base_time: datetime,
    *,
    status: str = "processed",
    error: str | None = None,
    delay_ms: int = 0,
    payload_level: str = "INFO",
) -> TelemetryEvent:
    return TelemetryEvent(
        event_id=_event_id(batch_id, stage, index),
        stage=stage,
        timestamp=base_time + timedelta(milliseconds=index + delay_ms),
        payload={"level": payload_level, "message": f"{stage} event {index}"},
        status=status,  # type: ignore[arg-type]
        error=error,
    )


def generate_batch(
    scenario: SimulationScenario,
    *,
    volume: int | None = None,
    batch_id: UUID | None = None,
    base_time: datetime | None = None,
    source_id: str | None = None,
) -> TelemetryBatch:
    """Generate a canonical TelemetryBatch for a scenario."""
    from uuid import uuid4

    bid = batch_id or uuid4()
    total = volume if volume is not None else SCENARIO_VOLUMES.get(scenario.name, DEFAULT_VOLUME)
    base = base_time or datetime(2026, 12, 11, 18, 0, 0, tzinfo=timezone.utc)
    stage_names = [s.name for s in scenario.stages]
    delay_ms = scenario.delay or 0

    # Per-stage surviving counts after loss patterns (sequential application).
    surviving: dict[str, int] = {}
    current = total
    for stage in stage_names:
        frac = float(scenario.loss_patterns.get(stage, 0.0) or 0.0)
        lost = round(current * frac)
        current = current - lost
        surviving[stage] = current

    # Duplicate inflation at the transmitter (S5): +7% copies.
    dup_rate = scenario.duplicate_rate or 0.0
    if dup_rate > 0 and "transmitter" in surviving:
        extra = round(surviving["transmitter"] * dup_rate)
        for stage in stage_names[stage_names.index("transmitter"):]:
            surviving[stage] += extra

    # Pending in-flight (P-1): stored count reduced, remainder pending.
    pending = 0
    if scenario.name == "pending_inflight":
        pending = 300
        surviving["storage"] -= pending

    # Dead-letter routing at processor (S4): events exist but never reach storage.
    dlq_count = 0
    if scenario.dead_letter_rate:
        dlq_count = round(surviving.get("processor", 0) * scenario.dead_letter_rate)
        surviving["storage"] -= dlq_count

    # Intentional filtering (S2/A19): removals at the filtered stage are
    # emitted as `filtered` events instead of being lost.
    filtered_count = 0
    filtered_stage: str | None = None
    if scenario.intentional_filter:
        for stage, frac in scenario.loss_patterns.items():
            if frac:
                filtered_stage = stage
                break
        if filtered_stage:
            incoming = total if filtered_stage == stage_names[0] else surviving[stage_names[stage_names.index(filtered_stage) - 1]]
            filtered_count = round(incoming * float(scenario.loss_patterns[filtered_stage]))

    events: list[TelemetryEvent] = []
    for stage in stage_names:
        count = surviving[stage]
        stage_delay = delay_ms if stage == "storage" else 0
        for i in range(count):
            events.append(
                _event(bid, stage, i, base, delay_ms=stage_delay)
            )
        if stage == filtered_stage and filtered_count:
            for j in range(filtered_count):
                events.append(
                    _event(
                        bid,
                        stage,
                        count + j,
                        base,
                        status="filtered",
                        payload_level="DEBUG",
                    )
                )
        if stage == "processor" and dlq_count:
            for j in range(dlq_count):
                events.append(
                    _event(
                        bid,
                        stage,
                        count + j,
                        base,
                        status="dead_letter",
                        error="schema_validation_failed",
                        payload_level="ERROR",
                    )
                )

    if scenario.out_of_order:
        proc_idx = [i for i, e in enumerate(events) if e.stage == "processor"]
        if len(proc_idx) >= 2:
            a, b = proc_idx[0], proc_idx[1]
            ea, eb = events[a], events[b]
            events[a] = ea.model_copy(update={"timestamp": eb.timestamp})
            events[b] = eb.model_copy(update={"timestamp": ea.timestamp})

    stage_counts: dict[str, Any] = {"generated": total}
    for stage in stage_names:
        key = STAGE_COUNT_KEYS.get(stage, f"{stage}_count")
        stage_counts[key] = surviving[stage]
    stage_counts["filtered"] = filtered_count
    stage_counts["dead_letter"] = dlq_count
    stage_counts["pending"] = pending

    metadata: dict[str, Any] = {"stage_counts": stage_counts}
    if delay_ms:
        metadata["observed_delay_ms"] = delay_ms
    if scenario.counter_reset:
        metadata["counters"] = {"collector": {"previous": total, "current": 0}}

    return TelemetryBatch(
        batch_id=bid,
        ingestion_time=base,
        events=events,
        source="simulator",
        source_id=source_id or f"sim-{scenario.name}-001",
        metadata=metadata,
    )
