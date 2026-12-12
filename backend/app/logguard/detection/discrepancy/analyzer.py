"""Pure analysis of pipeline stage counts (CP-15).

Two entry points:

``analyze_window(observation, definition, thresholds)``
    Compares every consecutive stage pair inside one window. Nothing is
    inferred beyond the counts themselves: a stage that reported no count is
    "insufficient", never zero.

``analyze_series(observations, definition, thresholds)``
    Aggregates windows for one source: persistence, sudden divergence,
    recovery and evidence-backed findings. Deterministic for a given input
    (no wall clock, no randomness).

Rules that prevent false positives
----------------------------------
* Accounted tallies (``filtered``, ``dead_letter``) are consumed **once**, at
  the earliest transition with a count drop. They are never subtracted twice.
* ``pending`` marks events as in flight: the transition can be "suspected" but
  never "confirmed".
* ``observed > expected`` is duplicate/retry inflation, never loss.
* A window still open, or delivered after the grace period, caps the state at
  "suspected".
* Below ``min_volume_threshold`` the absolute rule applies, and a single
  window stays "suspected" until consecutive windows corroborate it.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime

from app.logguard.detection.discrepancy.models import (
    ACCOUNTING_KEYS,
    DiscrepancyEvidence,
    DiscrepancyFinding,
    DiscrepancyState,
    PipelineDefinition,
    Priority,
    SourceSeriesAnalysis,
    TransitionResult,
    WindowAnalysis,
    WindowObservation,
)
from app.logguard.detection.discrepancy.thresholds import DiscrepancyThresholds

ENTRY_STAGE = "entry"
LOSSY_STATES = ("confirmed", "suspected")

_CONFIDENCE_BASE: Mapping[DiscrepancyState, float] = {
    "confirmed": 0.85,
    "suspected": 0.5,
    "insufficient": 0.2,
    "consistent": 0.9,
}
_REASON_PENALTY: Mapping[str, float] = {
    "low_volume": 0.15,
    "window_not_final": 0.1,
    "late_arrival": 0.2,
    "pending_in_flight": 0.15,
    "duplicate_inflation_above_tolerance": 0.1,
}


def _clamp(value: float, low: float = 0.05, high: float = 0.95) -> float:
    return round(max(low, min(high, value)), 2)


def transitions(definition: PipelineDefinition) -> list[tuple[str, str, str, str]]:
    """Return (from_label, from_count_key, to_stage, to_count_key) in order."""
    pairs: list[tuple[str, str, str, str]] = []
    first = definition.stages[0]
    pairs.append((ENTRY_STAGE, definition.entry_count_key, first, definition.count_key(first)))
    for upstream, downstream in zip(definition.stages, definition.stages[1:], strict=False):
        pairs.append(
            (upstream, definition.count_key(upstream), downstream, definition.count_key(downstream))
        )
    return pairs


def _crosses_threshold(
    unexplained: int, expected: int, thresholds: DiscrepancyThresholds
) -> tuple[bool, str]:
    """Strict `>` comparison, matching the frozen detection semantics."""
    if expected >= thresholds.min_volume_threshold:
        return unexplained > expected * thresholds.loss_threshold_pct, "percentage"
    return unexplained > thresholds.absolute_missing_limit, "absolute"


def _evidence(
    kind: str,
    description: str,
    metrics: Mapping[str, object],
    timestamp: datetime,
) -> DiscrepancyEvidence:
    return DiscrepancyEvidence(
        kind=kind,  # type: ignore[arg-type]
        description=description,
        metrics=dict(metrics),
        timestamp=timestamp,
    )


def analyze_window(
    observation: WindowObservation,
    definition: PipelineDefinition,
    thresholds: DiscrepancyThresholds | None = None,
) -> WindowAnalysis:
    """Compare all stage pairs of one window."""
    th = thresholds or DiscrepancyThresholds()
    if observation.pipeline_id != definition.pipeline_id:
        raise ValueError("observation pipeline_id does not match the pipeline definition")

    counts = observation.counts
    pool: dict[str, int] = {
        key: max(int(counts.get(key, 0)), 0) for key in ACCOUNTING_KEYS
    }
    duplicate_pool = max(int(counts.get("duplicates", 0)), 0)
    late = observation.is_late(th)

    results: list[TransitionResult] = []
    evidence: list[DiscrepancyEvidence] = []

    for _, from_key, to_stage, to_key in transitions(definition):
        expected_raw = counts.get(from_key)
        observed_raw = counts.get(to_key)
        from_stage = _stage_label(from_key, definition, default=ENTRY_STAGE)

        if expected_raw is None or observed_raw is None:
            missing_key = from_key if expected_raw is None else to_key
            results.append(
                TransitionResult(
                    from_stage=from_stage,
                    to_stage=to_stage,
                    expected=expected_raw,
                    observed=observed_raw,
                    missing=0,
                    unexplained_missing=0,
                    duplicate_count=0,
                    discrepancy_pct=0.0,
                    threshold_applied="none",
                    state="insufficient",
                    confidence=_CONFIDENCE_BASE["insufficient"],
                    reasons=(f"stage_count_missing:{missing_key}",),
                )
            )
            evidence.append(
                _evidence(
                    "insufficient_telemetry",
                    f"No {missing_key} count reported for window {_iso(observation.window_start)}; "
                    f"the {from_stage} -> {to_stage} transition cannot be evaluated",
                    {"stage": to_stage, "missing_count_key": missing_key},
                    observation.window_end,
                )
            )
            continue

        expected = int(expected_raw)
        observed = int(observed_raw)
        timestamp = observation.window_end

        if observed > expected:
            results.append(
                _inflation_result(
                    from_stage,
                    to_stage,
                    expected,
                    observed,
                    duplicate_pool,
                    th,
                    timestamp,
                    evidence,
                )
            )
            continue

        raw_missing = expected - observed
        if raw_missing <= 0:
            results.append(
                TransitionResult(
                    from_stage=from_stage,
                    to_stage=to_stage,
                    expected=expected,
                    observed=observed,
                    missing=0,
                    unexplained_missing=0,
                    duplicate_count=0,
                    discrepancy_pct=0.0,
                    threshold_applied="none",
                    state="consistent",
                    confidence=_CONFIDENCE_BASE["consistent"],
                    reasons=("counts_equal",) if raw_missing == 0 else ("no_traffic",),
                )
            )
            continue

        remaining = raw_missing
        accounted: dict[str, int] = {}
        for key in ("filtered", "dead_letter"):
            used = min(pool[key], remaining)
            if used:
                accounted[key] = used
                pool[key] -= used
                remaining -= used
        in_flight = min(pool["pending"], remaining)
        if in_flight:
            accounted["pending"] = in_flight
            pool["pending"] -= in_flight
        unexplained = remaining - in_flight

        crossed, applied = _crosses_threshold(unexplained, expected, th)
        reasons: list[str] = []
        pct = unexplained / expected if expected else 0.0

        if not crossed:
            state: DiscrepancyState = "consistent"
            if accounted:
                reasons.append("explained_by_accounting:" + ",".join(sorted(accounted)))
            else:
                reasons.append(f"below_threshold:{applied}")
        else:
            reasons.append("missing_events")
            if applied == "absolute":
                reasons.append("low_volume")
            if not observation.is_final:
                reasons.append("window_not_final")
            if late:
                reasons.append("late_arrival")
            if in_flight:
                reasons.append("pending_in_flight")
            confirmed = not any(
                flag in reasons
                for flag in ("low_volume", "window_not_final", "late_arrival", "pending_in_flight")
            )
            state = "confirmed" if confirmed else "suspected"

        if accounted.get("filtered"):
            evidence.append(
                _evidence(
                    "intentional_filtering",
                    f"{accounted['filtered']} of {raw_missing} missing events at {to_stage} "
                    "were intentionally filtered",
                    {"stage": to_stage, "filtered_count": accounted["filtered"]},
                    timestamp,
                )
            )
        if accounted.get("dead_letter"):
            evidence.append(
                _evidence(
                    "dead_letter",
                    f"{accounted['dead_letter']} of {raw_missing} missing events at {to_stage} "
                    "reached the dead-letter queue",
                    {"stage": to_stage, "dead_letter_count": accounted["dead_letter"]},
                    timestamp,
                )
            )
        if in_flight:
            evidence.append(
                _evidence(
                    "pending_in_flight",
                    f"{in_flight} events at {to_stage} may still be in flight; "
                    "loss cannot be confirmed",
                    {
                        "stage": to_stage,
                        "pending_count": in_flight,
                        "raw_missing": raw_missing,
                    },
                    timestamp,
                )
            )
        if late:
            evidence.append(
                _evidence(
                    "late_arrival",
                    f"Window {_iso(observation.window_start)} arrived after the "
                    f"{th.late_arrival_grace_seconds}s grace period; delay may explain the gap",
                    {
                        "stage": to_stage,
                        "received_at": _iso(observation.received_at),
                        "window_end": _iso(observation.window_end),
                    },
                    timestamp,
                )
            )
        if state in LOSSY_STATES:
            evidence.append(
                _evidence(
                    "stage_count_gap",
                    f"{unexplained} unexplained missing events at {to_stage}: "
                    f"{expected} expected from {from_stage}, {observed} observed "
                    f"({pct * 100:.1f}%)",
                    {
                        "from_stage": from_stage,
                        "stage": to_stage,
                        "expected": expected,
                        "observed": observed,
                        "raw_missing": raw_missing,
                        "missing_count": raw_missing,
                        "unexplained_count": unexplained,
                        "discrepancy_pct": round(pct, 4),
                        "threshold_applied": applied,
                        "state": state,
                        "window_start": _iso(observation.window_start),
                        "window_end": _iso(observation.window_end),
                        "accounted": dict(accounted),
                    },
                    timestamp,
                )
            )

        results.append(
            TransitionResult(
                from_stage=from_stage,
                to_stage=to_stage,
                expected=expected,
                observed=observed,
                missing=raw_missing,
                unexplained_missing=unexplained,
                duplicate_count=0,
                discrepancy_pct=round(pct, 4),
                threshold_applied=applied,  # type: ignore[arg-type]
                state=state,
                confidence=_confidence(state, reasons),
                accounted=accounted,
                reasons=tuple(reasons),
            )
        )

    return _build_window_analysis(observation, results, evidence, counts, definition)


def _stage_label(from_key: str, definition: PipelineDefinition, *, default: str) -> str:
    if from_key == definition.entry_count_key:
        return ENTRY_STAGE
    for stage, key in definition.count_keys.items():
        if key == from_key:
            return stage
    return default


def _inflation_result(
    from_stage: str,
    to_stage: str,
    expected: int,
    observed: int,
    duplicate_pool: int,
    thresholds: DiscrepancyThresholds,
    timestamp: datetime,
    evidence: list[DiscrepancyEvidence],
) -> TransitionResult:
    excess = observed - expected
    accounted = min(excess, duplicate_pool)
    unexplained_excess = excess - accounted
    pct = unexplained_excess / expected if expected else (1.0 if unexplained_excess else 0.0)
    above_tolerance = pct > thresholds.duplicate_tolerance_pct
    state: DiscrepancyState = "suspected" if above_tolerance else "consistent"
    reasons = (
        ("duplicate_inflation_above_tolerance",) if above_tolerance else ("duplicate_or_retry",)
    )
    evidence.append(
        _evidence(
            "duplicate_or_retry",
            f"{to_stage} reported {observed} events for {expected} expected from {from_stage}: "
            f"{excess} duplicate/retry event(s), not loss",
            {
                "from_stage": from_stage,
                "stage": to_stage,
                "expected": expected,
                "observed": observed,
                "duplicate_count": excess,
                "duplicate_pct": round(pct, 4),
                "state": state,
            },
            timestamp,
        )
    )
    return TransitionResult(
        from_stage=from_stage,
        to_stage=to_stage,
        expected=expected,
        observed=observed,
        missing=0,
        unexplained_missing=0,
        duplicate_count=excess,
        discrepancy_pct=0.0,
        threshold_applied="none",
        state=state,
        confidence=_confidence(state, reasons),
        accounted={"duplicates": accounted} if accounted else {},
        reasons=reasons,
    )


def _confidence(state: DiscrepancyState, reasons: Sequence[str]) -> float:
    score = _CONFIDENCE_BASE[state]
    for reason in reasons:
        score -= _REASON_PENALTY.get(reason, 0.0)
    return _clamp(score)


def _build_window_analysis(
    observation: WindowObservation,
    results: Sequence[TransitionResult],
    evidence: list[DiscrepancyEvidence],
    counts: Mapping[str, int],
    definition: PipelineDefinition,
) -> WindowAnalysis:
    lossy = [
        item
        for item in results
        if item.state in LOSSY_STATES and item.unexplained_missing > 0
    ]

    first_stage: str | None = None
    location_certain = False
    if lossy:
        first_index = results.index(lossy[0])
        prior = results[:first_index]
        first_stage = lossy[0].to_stage
        # The exact stage is only claimed when every upstream comparison was
        # measured and clean, and the finding itself is confirmed.
        location_certain = lossy[0].state == "confirmed" and all(
            item.state == "consistent" for item in prior
        )

    if any(item.state == "confirmed" for item in lossy):
        state: DiscrepancyState = "confirmed"
    elif lossy:
        state = "suspected"
    elif any(item.state == "insufficient" for item in results):
        state = "insufficient"
    else:
        state = "consistent"

    missing_total = sum(item.unexplained_missing for item in lossy)
    denominator = int(counts.get(definition.entry_count_key, 0) or 0)
    if not denominator and lossy and lossy[0].expected is not None:
        denominator = lossy[0].expected
    pct = missing_total / denominator if denominator else 0.0

    reasons: list[str] = []
    for item in results:
        reasons.extend(item.reasons)

    return WindowAnalysis(
        pipeline_id=observation.pipeline_id,
        source_id=observation.source_id,
        window_start=observation.window_start,
        window_end=observation.window_end,
        transitions=tuple(results),
        state=state,
        first_discrepancy_stage=first_stage,
        location_certain=location_certain,
        missing_total=missing_total,
        discrepancy_pct=round(pct, 4),
        reasons=tuple(sorted(set(reasons))),
        evidence=tuple(evidence),
    )


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


# ---------------------------------------------------------------------------
# Series analysis
# ---------------------------------------------------------------------------


def analyze_series(
    observations: Iterable[WindowObservation],
    definition: PipelineDefinition,
    thresholds: DiscrepancyThresholds | None = None,
) -> SourceSeriesAnalysis:
    """Aggregate all windows of one source and derive discrepancy findings."""
    th = thresholds or DiscrepancyThresholds()
    raw = list(observations)
    if any(item.pipeline_id != definition.pipeline_id for item in raw):
        raise ValueError("all observations must belong to the definition's pipeline")
    if not raw:
        return SourceSeriesAnalysis(
            pipeline_id=definition.pipeline_id,
            source_id="",
            windows=(),
            findings=(),
            latest=None,
        )

    source_id = raw[0].source_id
    if any(item.source_id != source_id for item in raw):
        raise ValueError("analyze_series handles one source at a time")

    ordered = sorted(raw, key=lambda item: item.window_start)
    out_of_order = sum(
        1 for given, sorted_item in zip(raw, ordered, strict=False) if given is not sorted_item
    )

    merged: dict[datetime, WindowObservation] = {}
    for item in ordered:
        existing = merged.get(item.window_start)
        merged[item.window_start] = item if existing is None else existing.merge(item)
    windows = [merged[start] for start in sorted(merged)]

    analyses = [analyze_window(item, definition, th) for item in windows]
    findings: list[DiscrepancyFinding] = []

    window_seconds = th.window_seconds
    for from_key_pair in transitions(definition):
        from_stage = _stage_label(from_key_pair[1], definition, default=ENTRY_STAGE)
        to_stage = from_key_pair[2]

        series: list[tuple[WindowAnalysis, TransitionResult]] = []
        for analysis in analyses:
            result = analysis.transition(from_stage, to_stage)
            if result is not None:
                series.append((analysis, result))

        lossy_indexes = [
            index
            for index, (_, result) in enumerate(series)
            if result.state in LOSSY_STATES and result.unexplained_missing > 0
        ]
        if not lossy_indexes:
            continue

        finding = _build_finding(
            definition, series, lossy_indexes, out_of_order, th, window_seconds
        )
        if finding is not None:
            findings.append(finding)

    return SourceSeriesAnalysis(
        pipeline_id=definition.pipeline_id,
        source_id=source_id,
        windows=tuple(analyses),
        findings=tuple(findings),
        latest=analyses[-1] if analyses else None,
        out_of_order_windows=out_of_order,
    )


def _build_finding(
    definition: PipelineDefinition,
    series: Sequence[tuple[WindowAnalysis, TransitionResult]],
    lossy_indexes: Sequence[int],
    out_of_order: int,
    thresholds: DiscrepancyThresholds,
    window_seconds: int,
) -> DiscrepancyFinding | None:
    first_index = lossy_indexes[0]
    last_index = lossy_indexes[-1]
    first_analysis, first_result = series[first_index]
    last_analysis, _ = series[last_index]

    # Longest consecutive run, and the run that ends at the last lossy window.
    runs: list[list[int]] = []
    current: list[int] = []
    for index in lossy_indexes:
        if current:
            previous_start = series[current[-1]][0].window_start
            gap = (series[index][0].window_start - previous_start).total_seconds()
            if gap > thresholds.max_window_gap_windows * window_seconds + window_seconds / 2:
                runs.append(current)
                current = []
        current.append(index)
    if current:
        runs.append(current)
    max_run = max(len(run) for run in runs)
    current_run = len(runs[-1])

    # Sudden divergence: a clean -> lossy change, or a large jump in share.
    sudden = False
    sudden_jump: float | None = None
    for index in lossy_indexes:
        pct = series[index][1].discrepancy_pct
        if index == 0:
            previous_pct = 0.0
            previous_lossy = False
        else:
            previous_result = series[index - 1][1]
            previous_pct = previous_result.discrepancy_pct
            # Inflation-only windows are not loss, so they count as clean here.
            previous_lossy = (
                previous_result.state in LOSSY_STATES
                and previous_result.unexplained_missing > 0
            )
        jump = pct - previous_pct
        if not previous_lossy and index > 0:
            sudden = True
            sudden_jump = max(sudden_jump or 0.0, round(pct, 4))
        elif previous_lossy and jump >= thresholds.sudden_jump_pct:
            sudden = True
            sudden_jump = max(sudden_jump or 0.0, round(jump, 4))

    # Recovery: consecutive clean windows after the last lossy one.
    recovery_run = 0
    recovered_at: datetime | None = None
    for analysis, result in series[last_index + 1 :]:
        clean = (
            result.state == "consistent"
            and result.unexplained_missing == 0
            and (result.expected or 0) > 0
            and (result.discrepancy_pct or 0.0) <= thresholds.recovery_tolerance_pct
        )
        if not clean:
            break
        recovery_run += 1
        if recovery_run == thresholds.recovery_windows:
            recovered_at = analysis.window_start
    recovered = recovery_run >= thresholds.recovery_windows

    # A low-volume discrepancy needs corroboration before it is confirmed.
    low_volume_only = all(
        series[index][1].threshold_applied == "absolute" for index in lossy_indexes
    )
    states = {series[index][1].state for index in lossy_indexes}
    state: str = "confirmed" if "confirmed" in states else "suspected"
    reasons = sorted(
        {
            reason
            for index in lossy_indexes
            for reason in series[index][1].reasons
            if reason not in ("missing_events",)
        }
    )
    low_volume_corroborated = (
        state == "suspected"
        and low_volume_only
        and current_run >= thresholds.low_volume_confirm_windows
    )
    if low_volume_corroborated:
        state = "confirmed"
        reasons.append("low_volume_corroborated")
    if max_run >= thresholds.persist_windows:
        reasons.append("persistent_run")
    if sudden:
        reasons.append("sudden_divergence")
    if recovered:
        reasons.append("recovered")
    if out_of_order:
        reasons.append("out_of_order_delivery")

    peak_pct = max(series[index][1].discrepancy_pct for index in lossy_indexes)
    missing_total = sum(series[index][1].unexplained_missing for index in lossy_indexes)
    expected_total = sum(series[index][1].expected or 0 for index in lossy_indexes)
    # This finding's location is only confirmed when the window itself named
    # this transition's stage as the first divergence and the window evidence
    # supported that. A downstream finding behind an upstream loss is not
    # confirmed.
    location_certain = all(
        series[index][0].first_discrepancy_stage == series[index][1].to_stage
        and series[index][0].location_certain
        for index in lossy_indexes
    )
    telemetry_insufficient = series[-1][1].state == "insufficient"

    priority = discrepancy_priority(
        state=state,  # type: ignore[arg-type]
        discrepancy_pct=peak_pct,
        persistent=max_run >= thresholds.persist_windows,
    )
    confidence = _finding_confidence(
        state=state,  # type: ignore[arg-type]
        window_count=len(lossy_indexes),
        persistent=max_run >= thresholds.persist_windows,
        location_certain=location_certain,
        reasons=reasons,
    )

    evidence = _finding_evidence(
        series=series,
        last_index=last_index,
        recovered=recovered,
        recovered_at=recovered_at,
        sudden=sudden,
        persistent=max_run >= thresholds.persist_windows,
        recovery_run=recovery_run,
        peak_pct=peak_pct,
        missing_total=missing_total,
        thresholds=thresholds,
    )

    return DiscrepancyFinding(
        pipeline_id=definition.pipeline_id,
        source_id=first_analysis.source_id,
        from_stage=first_result.from_stage,
        to_stage=first_result.to_stage,
        # A finding is bound to one transition: its first divergence stage is
        # that transition's downstream stage. `location_certain` says whether
        # the location can be claimed.
        first_discrepancy_stage=first_result.to_stage,
        state=state,  # type: ignore[arg-type]
        priority=priority,
        first_seen=first_analysis.window_start,
        last_seen=last_analysis.window_end,
        window_count=len(lossy_indexes),
        consecutive_windows=current_run,
        max_consecutive_windows=max_run,
        peak_discrepancy_pct=round(peak_pct, 4),
        missing_total=missing_total,
        expected_total=expected_total,
        sudden=sudden,
        sudden_jump_pct=sudden_jump,
        persistent=max_run >= thresholds.persist_windows,
        recovered=recovered,
        recovered_at=recovered_at,
        recovery_windows=recovery_run,
        location_certain=location_certain,
        telemetry_insufficient=telemetry_insufficient,
        confidence=confidence,
        reasons=tuple(sorted(set(reasons))),
        evidence=tuple(evidence),
    )


def discrepancy_priority(
    *, state: str, discrepancy_pct: float, persistent: bool
) -> Priority:
    """Severity mapping for discrepancy findings (documented in the interface doc)."""
    if state == "suspected":
        return "high" if discrepancy_pct >= 0.10 else "medium"
    if discrepancy_pct >= 0.10:
        return "critical"
    if discrepancy_pct > 0.05:
        return "high"
    return "high" if persistent else "medium"


def _finding_confidence(
    *,
    state: str,
    window_count: int,
    persistent: bool,
    location_certain: bool,
    reasons: Sequence[str],
) -> float:
    score = 0.6 if state == "confirmed" else 0.4
    score += min(window_count, 3) * 0.05
    if persistent:
        score += 0.1
    if "low_volume_corroborated" in reasons:
        score -= 0.05
    if any(reason in reasons for reason in ("late_arrival", "pending_in_flight")):
        score -= 0.15
    if not location_certain:
        score -= 0.2
    if "out_of_order_delivery" in reasons:
        score -= 0.05
    return _clamp(score)


def _finding_evidence(
    *,
    series: Sequence[tuple[WindowAnalysis, TransitionResult]],
    last_index: int,
    recovered: bool,
    recovered_at: datetime | None,
    sudden: bool,
    persistent: bool,
    recovery_run: int,
    peak_pct: float,
    missing_total: int,
    thresholds: DiscrepancyThresholds,
) -> list[DiscrepancyEvidence]:
    evidence: list[DiscrepancyEvidence] = []
    analysis, result = series[last_index]
    for item in analysis.evidence:
        if item.kind in (
            "stage_count_gap",
            "pending_in_flight",
            "late_arrival",
            "intentional_filtering",
            "dead_letter",
        ):
            metrics = item.metrics_dict()
            if metrics.get("stage") in (None, result.to_stage):
                evidence.append(item)

    if persistent:
        evidence.append(
            _evidence(
                "persistent_discrepancy",
                f"Discrepancy at {result.to_stage} persisted for at least "
                f"{thresholds.persist_windows} consecutive windows",
                {
                    "stage": result.to_stage,
                    "peak_discrepancy_pct": round(peak_pct, 4),
                    "missing_total": missing_total,
                    "threshold_windows": thresholds.persist_windows,
                },
                analysis.window_end,
            )
        )
    if sudden:
        evidence.append(
            _evidence(
                "sudden_divergence",
                f"Counts at {result.to_stage} diverged suddenly at "
                f"{analysis.window_start.isoformat()}",
                {
                    "stage": result.to_stage,
                    "peak_discrepancy_pct": round(peak_pct, 4),
                    "threshold_pct": thresholds.sudden_jump_pct,
                },
                analysis.window_end,
            )
        )
    if recovered:
        evidence.append(
            _evidence(
                "recovery",
                f"Counts at {result.to_stage} returned to the expected range for "
                f"{recovery_run} consecutive window(s)",
                {
                    "stage": result.to_stage,
                    "recovery_windows": recovery_run,
                    "recovered_at": _iso(recovered_at),
                    "tolerance_pct": thresholds.recovery_tolerance_pct,
                },
                recovered_at or analysis.window_end,
            )
        )
    return evidence
