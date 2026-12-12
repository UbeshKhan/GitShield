"""Public data contract for pipeline discrepancy detection (CP-15).

These are the *only* types the CP-15 engine exchanges with the rest of
GitShield. They are frozen dataclasses with no I/O and no ORM dependency, so
the feature can be integrated without touching shared models (see
``docs/logguard/PIPELINE_DISCREPANCY_INTERFACE.md``).

Vocabulary
----------
expected  count entering a transition, taken from the *observed* count of the
          upstream stage (never invented).
observed  count reported by the downstream stage.
missing   raw count gap, `expected - observed`.
unexplained
          part of `missing` that no available evidence can explain (accounted
          tallies and in-flight events are removed).
state     ``confirmed`` | ``suspected`` | ``insufficient`` | ``consistent``.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

DiscrepancyState = Literal["confirmed", "suspected", "insufficient", "consistent"]
EvidenceKind = Literal[
    "stage_count_gap",
    "persistent_discrepancy",
    "sudden_divergence",
    "pending_in_flight",
    "late_arrival",
    "duplicate_or_retry",
    "intentional_filtering",
    "dead_letter",
    "insufficient_telemetry",
    "recovery",
]
Priority = Literal["low", "medium", "high", "critical"]

#: Stage name -> stage_counts key, in default pipeline order.
DEFAULT_COUNT_KEYS: Mapping[str, str] = {
    "collector": "collected",
    "transmitter": "transmitted",
    "processor": "processed",
    "storage": "stored",
}
DEFAULT_STAGE_ORDER: tuple[str, ...] = tuple(DEFAULT_COUNT_KEYS)

#: Batch-level tallies that explain a count drop without being a permanent loss.
ACCOUNTING_KEYS: tuple[str, ...] = ("filtered", "dead_letter", "pending")


@dataclass(frozen=True)
class PipelineDefinition:
    """The stages whose counts must agree, in pipeline order."""

    pipeline_id: UUID
    stages: tuple[str, ...] = DEFAULT_STAGE_ORDER
    count_keys: Mapping[str, str] = field(default_factory=lambda: dict(DEFAULT_COUNT_KEYS))
    #: Count key holding the expected count entering the first stage.
    entry_count_key: str = "generated"

    def __post_init__(self) -> None:
        if not self.stages:
            raise ValueError("PipelineDefinition needs at least one stage")
        known = set(self.count_keys)
        unknown = [s for s in self.stages if s not in known]
        if unknown:
            raise ValueError(f"No count key configured for stages: {unknown}")

    def count_key(self, stage: str) -> str:
        return self.count_keys[stage]


@dataclass(frozen=True)
class WindowObservation:
    """One stage-count sample for one source over one observation window.

    `counts` uses the frozen ``stage_counts`` convention
    (``generated``/``collected``/``transmitted``/``processed``/``stored`` plus
    optional ``filtered``/``dead_letter``/``pending``/``duplicates``).
    A missing key means "this stage reported nothing" — never zero.
    """

    pipeline_id: UUID
    source_id: str
    window_start: datetime
    window_end: datetime
    counts: Mapping[str, int]
    #: When the collector delivered the sample. Late delivery caps the state at
    #: "suspected": the missing events may simply not have arrived yet.
    received_at: datetime | None = None
    #: False while the window is still open (batching / grace period).
    is_final: bool = True

    def __post_init__(self) -> None:
        if self.window_end < self.window_start:
            raise ValueError("window_end must be >= window_start")
        if not self.source_id:
            raise ValueError("source_id must not be empty")
        for key, value in self.counts.items():
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"count {key!r} must be a non-negative integer")

    @property
    def key(self) -> tuple[str, datetime]:
        return (self.source_id, self.window_start)

    def merge(self, other: WindowObservation) -> WindowObservation:
        """Merge a retry/re-delivery of the same window.

        Per-key max is used: a retry re-sends the same counters, and a later
        corrected sample never lowers a monotonic counter.
        """
        if (self.pipeline_id, self.source_id, self.window_start) != (
            other.pipeline_id,
            other.source_id,
            other.window_start,
        ):
            raise ValueError("only observations of the same pipeline/source/window can merge")
        merged = dict(self.counts)
        for key, value in other.counts.items():
            merged[key] = max(merged.get(key, 0), value)
        return WindowObservation(
            pipeline_id=self.pipeline_id,
            source_id=self.source_id,
            window_start=self.window_start,
            window_end=max(self.window_end, other.window_end),
            counts=merged,
            received_at=_latest(self.received_at, other.received_at),
            is_final=self.is_final and other.is_final,
        )

    def is_late(self, thresholds: Any) -> bool:
        """True when the sample arrived after the grace period."""
        if self.received_at is None:
            return False
        grace = timedelta(seconds=thresholds.late_arrival_grace_seconds)
        return self.received_at > self.window_end + grace


def _latest(a: datetime | None, b: datetime | None) -> datetime | None:
    if a is None:
        return b
    if b is None:
        return a
    return max(a, b)


@dataclass(frozen=True)
class TransitionResult:
    """Comparison of one upstream/downstream stage pair."""

    from_stage: str
    to_stage: str
    expected: int | None
    observed: int | None
    missing: int
    unexplained_missing: int
    duplicate_count: int
    discrepancy_pct: float
    threshold_applied: Literal["percentage", "absolute", "none"]
    state: DiscrepancyState
    confidence: float
    accounted: Mapping[str, int] = field(default_factory=dict)
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class DiscrepancyEvidence:
    """One evidence unit backing (or refuting) a discrepancy."""

    kind: EvidenceKind
    description: str
    metrics: Mapping[str, Any]
    timestamp: datetime
    id: UUID = field(default_factory=uuid4)

    def metrics_dict(self) -> dict[str, Any]:
        return dict(self.metrics)


@dataclass(frozen=True)
class WindowAnalysis:
    """Result of comparing all stages inside one window."""

    pipeline_id: UUID
    source_id: str
    window_start: datetime
    window_end: datetime
    transitions: tuple[TransitionResult, ...]
    state: DiscrepancyState
    first_discrepancy_stage: str | None
    location_certain: bool
    missing_total: int
    discrepancy_pct: float
    reasons: tuple[str, ...] = ()
    evidence: tuple[DiscrepancyEvidence, ...] = ()

    def transition(self, from_stage: str, to_stage: str) -> TransitionResult | None:
        for item in self.transitions:
            if item.from_stage == from_stage and item.to_stage == to_stage:
                return item
        return None

    @property
    def has_discrepancy(self) -> bool:
        return any(t.state in ("confirmed", "suspected") for t in self.transitions)


@dataclass(frozen=True)
class DiscrepancyFinding:
    """A discrepancy for one transition, aggregated over many windows."""

    pipeline_id: UUID
    source_id: str
    from_stage: str
    to_stage: str
    first_discrepancy_stage: str
    state: Literal["confirmed", "suspected"]
    priority: Priority
    first_seen: datetime
    last_seen: datetime
    window_count: int
    consecutive_windows: int
    max_consecutive_windows: int
    peak_discrepancy_pct: float
    missing_total: int
    expected_total: int
    sudden: bool
    sudden_jump_pct: float | None
    persistent: bool
    recovered: bool
    recovered_at: datetime | None
    recovery_windows: int
    location_certain: bool
    confidence: float
    reasons: tuple[str, ...] = ()
    evidence: tuple[DiscrepancyEvidence, ...] = ()
    telemetry_insufficient: bool = False

    @property
    def dedup_key(self) -> str:
        return f"{self.pipeline_id}:{self.source_id}:{self.from_stage}->{self.to_stage}"

    @property
    def recovery_status(self) -> str:
        if self.recovered:
            return "recovered"
        if self.telemetry_insufficient:
            return "unverified"
        if self.recovery_windows > 0:
            return "recovering"
        return "not_recovered"


@dataclass(frozen=True)
class SourceSeriesAnalysis:
    """All windows of one source for one pipeline, plus derived findings."""

    pipeline_id: UUID
    source_id: str
    windows: tuple[WindowAnalysis, ...]
    findings: tuple[DiscrepancyFinding, ...]
    latest: WindowAnalysis | None = None
    out_of_order_windows: int = 0


@dataclass(frozen=True)
class DiscrepancyIncident:
    """Feature-owned incident snapshot (not yet a frozen GitShield Incident)."""

    id: UUID
    dedup_key: str
    pipeline_id: UUID
    source_id: str
    from_stage: str
    to_stage: str
    first_discrepancy_stage: str
    state: Literal["confirmed", "suspected"]
    priority: Priority
    status: Literal["open", "recovered"]
    detected_at: datetime
    last_seen_at: datetime
    recovered_at: datetime | None
    occurrence_count: int
    peak_discrepancy_pct: float
    missing_total: int
    expected_total: int
    persistent: bool
    sudden: bool
    location_certain: bool
    confidence: float
    recovery_status: str
    evidence: tuple[DiscrepancyEvidence, ...] = ()
    revision: int = 1
