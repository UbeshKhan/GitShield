"""Detection engine (Person 2).

Implements the ten algorithms in LOGGUARD_DETECTION_SPEC.md §2 against the
frozen semantics in LOGGUARD_CONTRACT_TEST_MATRIX.md §2:

- Strict `>` comparisons (§2.2): percentage path when
  `expected >= MIN_VOLUME_THRESHOLD`, absolute path otherwise
  (`ABSOLUTE_LOSS_LIMIT=5` fires only at >= 6 unexplained missing).
- Unexplained loss (§2.3): `raw - filtered - dead_letter - pending`;
  pending/filtered/accounted-DLQ records never count as permanent loss.
- Counter resets (§2.3 rule 5): cross-batch counter decrease emits
  `counter_reset` and rebaselines; never fed into Δ loss computation.
- Severity (§2.4): see `app/detection/severity.py`.
- Evidence metrics keys per type: matrix §1.6 (A15).

Evidence is grouped into incidents by priority: one incident per distinct
priority level per batch (highest-severity evidence first), so a batch
with both a critical loss and a low counter-reset yields two incidents.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from app.logguard.detection.severity import (
    Priority,
    dead_letter_priority,
    delay_priority,
    filtering_priority,
    loss_priority,
    low_priority,
)
from app.logguard.detection.thresholds import DetectionThresholds
from app.logguard.models.detection import DetectionEvidence
from app.logguard.models.incident import Incident
from app.logguard.models.telemetry import TelemetryBatch

STAGE_COUNT_KEYS: dict[str, str] = {
    "collector": "collected",
    "transmitter": "transmitted",
    "processor": "processed",
    "storage": "stored",
}
TRANSITIONS: list[tuple[str, str, str]] = [
    # (evidence type, expected key, actual key)
    ("collection_loss", "generated", "collected"),
    ("transmission_loss", "collected", "transmitted"),
    ("processing_loss", "transmitted", "processed"),
    ("processing_loss", "processed", "stored"),
]
PRIORITY_RANK: dict[str, int] = {"low": 0, "medium": 1, "high": 2, "critical": 3}


@dataclass
class DetectionResult:
    incidents: list[Incident] = field(default_factory=list)
    evidence: list[DetectionEvidence] = field(default_factory=list)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stage_counts(batch: TelemetryBatch) -> dict[str, int]:
    metadata = batch.metadata or {}
    counts = metadata.get("stage_counts")
    if isinstance(counts, dict) and counts:
        return {str(k): int(v) for k, v in counts.items()}
    # Fallback: derive from events (same convention as the normalizer).
    from collections import Counter

    per_stage = Counter(e.stage for e in batch.events)
    derived: dict[str, int] = {
        "generated": per_stage.get("collector", len(batch.events)),
        "filtered": sum(1 for e in batch.events if e.status == "filtered"),
        "dead_letter": sum(1 for e in batch.events if e.status == "dead_letter"),
        "pending": 0,
    }
    for stage, key in STAGE_COUNT_KEYS.items():
        derived[key] = per_stage.get(stage, 0)
    return derived


def _is_loss(unexplained: int, expected: int, thresholds: DetectionThresholds) -> tuple[bool, str]:
    if expected >= thresholds.min_volume_threshold:
        return unexplained > expected * thresholds.loss_threshold_pct, "percentage"
    return unexplained > thresholds.absolute_loss_limit, "absolute"


def _evidence(
    incident_id: UUID,
    evidence_type: str,
    description: str,
    metrics: dict[str, Any],
    timestamp: datetime,
) -> DetectionEvidence:
    return DetectionEvidence(
        id=uuid4(),
        incident_id=incident_id,
        type=evidence_type,  # type: ignore[arg-type]
        description=description,
        metrics=metrics,
        timestamp=timestamp,
    )


def detect(
    batch: TelemetryBatch,
    pipeline_id: UUID,
    thresholds: DetectionThresholds | None = None,
) -> DetectionResult:
    """Run all ten algorithms over a batch; returns incidents + evidence."""
    th = thresholds or DetectionThresholds()
    counts = _stage_counts(batch)
    metadata = batch.metadata or {}
    now = _now()

    filtered_total = counts.get("filtered", 0)
    dlq_total = counts.get("dead_letter", 0)
    pending_total = counts.get("pending", 0)

    # (priority, evidence-type, description, metrics) collected per algorithm.
    findings: list[tuple[Priority, str, str, dict[str, Any]]] = []

    # --- Algorithms 1-3: per-transition unexplained loss -------------------
    lossy: list[tuple[str, int, float, str]] = []  # (stage, unexplained, pct, threshold)
    for evidence_type, expected_key, actual_key in TRANSITIONS:
        expected = counts.get(expected_key, 0)
        actual = counts.get(actual_key, 0)
        raw_loss = expected - actual
        unexplained = raw_loss - filtered_total - dlq_total - pending_total
        if unexplained <= 0:
            continue
        is_loss, applied = _is_loss(unexplained, expected, th)
        if not is_loss:
            continue
        stage = actual_key[:-2] if actual_key.endswith("ed") else actual_key
        # Map count keys back to stage names for descriptions/metrics.
        stage_name = {
            "collected": "collector",
            "transmitted": "transmitter",
            "processed": "processor",
            "stored": "storage",
        }.get(actual_key, actual_key)
        pct = unexplained / expected if expected else 0.0
        lossy.append((stage_name, unexplained, pct, applied))
        findings.append(
            (
                loss_priority(pct, applied),
                evidence_type,
                f"{unexplained} of {expected} expected events missing at {stage_name} ({pct * 100:.1f}%)",
                {
                    "stage": stage_name,
                    "expected": expected,
                    "actual": actual,
                    "loss_count": raw_loss,
                    "loss_pct": round(pct, 4),
                    "filtered_count": filtered_total,
                    "dead_letter_count": dlq_total,
                    "pending_count": pending_total,
                    "unexplained_count": unexplained,
                    "threshold_applied": applied,
                },
            )
        )

    # --- Algorithm 10: multi-stage loss (>= 2 consecutive lossy stages) ----
    consecutive = _consecutive_lossy(lossy)
    if len(consecutive) >= 2:
        max_pct = max(p for _, _, p, _ in consecutive)
        applied = "percentage" if any(a == "percentage" for *_, a in consecutive) else "absolute"
        losses = {stage: unexplained for stage, unexplained, _, _ in consecutive}
        desc_parts = ", ".join(f"{s} ({u} missing)" for s, u, _, _ in consecutive)
        findings.append(
            (
                loss_priority(max_pct, applied),
                "multi_stage_loss",
                f"Loss detected at {len(consecutive)} consecutive stages: {desc_parts}",
                {
                    "stages": ["collector", "transmitter", "processor", "storage"],
                    "detected_stages": [s for s, _, _, _ in consecutive],
                    "losses": losses,
                },
            )
        )

    # --- Algorithm 4: intentional filtering --------------------------------
    if filtered_total > 0:
        # Attribute filtering to the stage whose count dropped by the
        # filtered amount (or the stage emitting filtered events).
        stage = _filtered_stage(batch, counts)
        total = counts.get("generated", 0)
        pct = filtered_total / total if total else 0.0
        findings.append(
            (
                filtering_priority(pct, th.filter_threshold_pct),
                "intentional_filtering",
                f"{filtered_total} of {total} events ({pct * 100:.1f}%) intentionally filtered at {stage}",
                {
                    "stage": stage,
                    "filtered_count": filtered_total,
                    "total_count": total,
                    "filtered_pct": round(pct, 4),
                    "threshold_pct": th.filter_threshold_pct,
                },
            )
        )

    # --- Algorithm 6: dead-letter queue ------------------------------------
    if dlq_total > 0:
        stage = _dead_letter_stage(batch, counts)
        total = counts.get("generated", 0)
        pct = dlq_total / total if total else 0.0
        findings.append(
            (
                dead_letter_priority(pct),
                "dead_letter",
                f"{dlq_total} events ({pct * 100:.1f}%) routed to dead-letter queue at {stage}",
                {
                    "stage": stage,
                    "dead_letter_count": dlq_total,
                    "total_count": total,
                    "dead_letter_pct": round(pct, 4),
                },
            )
        )

    # --- Algorithm 5: processing delay --------------------------------------
    observed_delay = metadata.get("observed_delay_ms")
    if isinstance(observed_delay, (int, float)) and observed_delay > th.delay_threshold_ms:
        findings.append(
            (
                delay_priority(),
                "processing_delay",
                f"Processing-to-storage latency {int(observed_delay)}ms exceeds {th.delay_threshold_ms}ms threshold",
                {
                    "stage": "storage",
                    "delay_ms": int(observed_delay),
                    "threshold_ms": th.delay_threshold_ms,
                },
            )
        )

    # --- Algorithm 7: duplicate inflation -----------------------------------
    for prev_key, next_key in (("collected", "transmitted"), ("transmitted", "processed"), ("processed", "stored")):
        prev = counts.get(prev_key, 0)
        nxt = counts.get(next_key, 0)
        if prev > 0 and nxt > prev * (1 + th.dup_threshold_pct):
            dup_count = nxt - prev
            dup_pct = dup_count / prev
            prev_stage = {"collected": "collector", "transmitted": "transmitter", "processed": "processor"}[prev_key]
            next_stage = {"transmitted": "transmitter", "processed": "processor", "stored": "storage"}[next_key]
            findings.append(
                (
                    low_priority(),
                    "duplicate_inflation",
                    f"{next_stage.capitalize()} count {nxt} exceeds {prev_stage} count {prev} by {dup_pct * 100:.1f}%",
                    {
                        "prev_stage": prev_stage,
                        "next_stage": next_stage,
                        "prev_count": prev,
                        "next_count": nxt,
                        "duplicate_count": dup_count,
                        "duplicate_pct": round(dup_pct, 4),
                        "threshold_pct": th.dup_threshold_pct,
                    },
                )
            )
            break

    # --- Algorithm 8: counter reset -----------------------------------------
    counters = metadata.get("counters") or {}
    if isinstance(counters, dict):
        for stage, pair in counters.items():
            if isinstance(pair, dict):
                previous = pair.get("previous")
                current = pair.get("current")
                if isinstance(previous, (int, float)) and isinstance(current, (int, float)) and current < previous:
                    findings.append(
                        (
                            low_priority(),
                            "counter_reset",
                            f"{stage.capitalize()} counter decreased from {int(previous)} to {int(current)} (possible restart/reset)",
                            {
                                "stage": stage,
                                "previous_counter": int(previous),
                                "current_counter": int(current),
                            },
                        )
                    )

    # --- Algorithm 9: out-of-order events ------------------------------------
    ooo = _out_of_order_evidence(batch)
    if ooo is not None:
        findings.append((low_priority(), "out_of_order", ooo[0], ooo[1]))

    if not findings:
        return DetectionResult()

    # Group evidence into one incident per priority level (highest first).
    findings.sort(key=lambda f: -PRIORITY_RANK[f[0]])
    by_priority: dict[str, list[tuple[str, str, dict[str, Any]]]] = {}
    for priority, etype, desc, metrics in findings:
        by_priority.setdefault(priority, []).append((etype, desc, metrics))

    incidents: list[Incident] = []
    all_evidence: list[DetectionEvidence] = []
    for priority in sorted(by_priority, key=lambda p: -PRIORITY_RANK[p]):
        incident_id = uuid4()
        items = by_priority[priority]
        evidence_items = [
            _evidence(incident_id, etype, desc, metrics, now) for etype, desc, metrics in items
        ]
        all_evidence.extend(evidence_items)
        incidents.append(
            Incident(
                id=incident_id,
                pipeline_id=pipeline_id,
                batch_id=batch.batch_id,
                detected_at=now,
                status="open",
                evidence=evidence_items,
                explanation=None,
                priority=priority,  # type: ignore[arg-type]
                created_by="system:detection-engine",
            )
        )
    return DetectionResult(incidents=incidents, evidence=all_evidence)


def _consecutive_lossy(lossy: list[tuple[str, int, float, str]]) -> list[tuple[str, int, float, str]]:
    order = ["collector", "transmitter", "processor", "storage"]
    by_stage = {stage: (stage, unexplained, pct, applied) for stage, unexplained, pct, applied in lossy}
    best: list[tuple[str, int, float, str]] = []
    run: list[tuple[str, int, float, str]] = []
    for stage in order:
        if stage in by_stage:
            run.append(by_stage[stage])
            if len(run) > len(best):
                best = list(run)
        else:
            run = []
    return best if len(best) >= 2 else []


def _filtered_stage(batch: TelemetryBatch, counts: dict[str, int]) -> str:
    for event in batch.events:
        if event.status == "filtered":
            return event.stage
    # Fall back: stage whose count dropped by (approximately) the filtered total.
    filtered = counts.get("filtered", 0)
    keys = [("generated", "collected", "collector"), ("collected", "transmitted", "transmitter"),
            ("transmitted", "processed", "processor"), ("processed", "stored", "storage")]
    for expected_key, actual_key, stage in keys:
        if counts.get(expected_key, 0) - counts.get(actual_key, 0) == filtered:
            return stage
    return "processor"


def _dead_letter_stage(batch: TelemetryBatch, counts: dict[str, int]) -> str:
    for event in batch.events:
        if event.status == "dead_letter":
            return event.stage
    return "processor"


def _out_of_order_evidence(batch: TelemetryBatch) -> tuple[str, dict[str, Any]] | None:
    by_stage: dict[str, list] = {}
    for event in batch.events:
        by_stage.setdefault(event.stage, []).append(event)
    for stage, events in by_stage.items():
        count = 0
        first_violation = None
        for prev, curr in zip(events, events[1:]):
            if curr.timestamp < prev.timestamp:
                count += 1
                if first_violation is None:
                    first_violation = (prev, curr)
        if count and first_violation is not None:
            prev, curr = first_violation
            desc = f"{count} out-of-order event{'s' if count != 1 else ''} detected at {stage} (timestamp decreased)"
            metrics = {
                "stage": stage,
                "event_id": str(curr.event_id),
                "previous_timestamp": prev.timestamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{prev.timestamp.microsecond // 1000:03d}Z",
                "current_timestamp": curr.timestamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{curr.timestamp.microsecond // 1000:03d}Z",
                "out_of_order_count": count,
            }
            return desc, metrics
    return None
