"""CP-15 pipeline discrepancy detection tests.

Deterministic fixtures only: explicit windows on a fixed timeline, no wall
clock, no sleeps. Covers the acceptance list in the CP-15 brief: equal counts,
missing events, sudden and persistent discrepancies, multiple sources, delayed
and out-of-order events, duplicates and retries, batching, low volume,
recovery, insufficient telemetry, incident deduplication and thresholds.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from app.logguard.detection.discrepancy import (
    DiscrepancyThresholds,
    DiscrepancyTracker,
    PipelineDefinition,
    WindowObservation,
    analyze_series,
    analyze_window,
)

PIPELINE_ID = UUID("550e8400-e29b-41d4-a716-446655440015")
DEFINITION = PipelineDefinition(pipeline_id=PIPELINE_ID)
T0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
WINDOW = 60

DEFAULTS = {"generated": 1000, "collected": 1000, "transmitted": 1000,
            "processed": 1000, "stored": 1000}


def make_obs(
    offset: int = 0,
    *,
    source: str = "app-1",
    is_final: bool = True,
    received_at: datetime | None = None,
    omit: tuple[str, ...] = (),
    **counts: int,
) -> WindowObservation:
    merged = {**DEFAULTS, **counts}
    for key in omit:
        merged.pop(key, None)
    start = T0 + timedelta(seconds=WINDOW * offset)
    return WindowObservation(
        pipeline_id=PIPELINE_ID,
        source_id=source,
        window_start=start,
        window_end=start + timedelta(seconds=WINDOW),
        counts=merged,
        received_at=received_at,
        is_final=is_final,
    )


def run(observations, thresholds: DiscrepancyThresholds | None = None):
    return analyze_series(observations, DEFINITION, thresholds)


# ---------------------------------------------------------------------------
# 1. Equal counts
# ---------------------------------------------------------------------------
def test_equal_counts_are_consistent():
    window = analyze_window(make_obs(), DEFINITION)
    assert window.state == "consistent"
    assert window.first_discrepancy_stage is None
    assert window.location_certain is False
    assert window.missing_total == 0
    assert all(item.state == "consistent" for item in window.transitions)
    assert run([make_obs(0), make_obs(1)]).findings == ()


def test_equal_counts_leave_no_incident():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(make_obs(0))
    result = tracker.evaluate(now=T0 + timedelta(minutes=5))
    assert result.new_incidents == ()
    assert tracker.open_incidents() == ()


# ---------------------------------------------------------------------------
# 2. Missing events between stages
# ---------------------------------------------------------------------------
def test_collection_gap_is_confirmed_with_evidence():
    window = analyze_window(make_obs(collected=900), DEFINITION)
    assert window.state == "confirmed"
    assert window.first_discrepancy_stage == "collector"
    assert window.location_certain is True
    assert window.missing_total == 100
    assert window.discrepancy_pct == pytest.approx(0.10)
    gap = [item for item in window.evidence if item.kind == "stage_count_gap"]
    assert len(gap) == 1
    metrics = gap[0].metrics_dict()
    assert metrics["expected"] == 1000
    assert metrics["observed"] == 900
    assert metrics["unexplained_count"] == 100
    assert metrics["threshold_applied"] == "percentage"


def test_processing_gap_reports_its_own_stage():
    window = analyze_window(make_obs(processed=940), DEFINITION)
    assert window.first_discrepancy_stage == "processor"
    assert window.location_certain is True
    assert window.missing_total == 60
    finding = run([make_obs(processed=940)]).findings[0]
    assert finding.to_stage == "processor"
    assert finding.priority == "high"


def test_upstream_gap_does_not_double_count_downstream():
    # One loss at the collector must produce exactly one finding.
    analysis = run([make_obs(collected=900, transmitted=900, processed=900, stored=900)])
    assert len(analysis.findings) == 1
    assert analysis.findings[0].to_stage == "collector"


def test_accounted_tally_is_consumed_once():
    # 100 filtered explains the first drop only; the second 100 is unexplained.
    window = analyze_window(make_obs(collected=900, transmitted=800, filtered=100), DEFINITION)
    first = window.transition("entry", "collector")
    second = window.transition("collector", "transmitter")
    assert first is not None and first.state == "consistent"
    assert second is not None and second.state == "confirmed"
    assert second.unexplained_missing == 100
    assert any(item.kind == "intentional_filtering" for item in window.evidence)


# ---------------------------------------------------------------------------
# 3. Sudden divergence
# ---------------------------------------------------------------------------
def test_sudden_divergence_detected():
    series = [make_obs(i) for i in range(3)] + [make_obs(3, transmitted=700)]
    finding = run(series).findings[0]
    assert finding.sudden is True
    assert finding.sudden_jump_pct == pytest.approx(0.30)
    assert "sudden_divergence" in finding.reasons
    assert any(item.kind == "sudden_divergence" for item in finding.evidence)


def test_gradual_change_is_not_sudden():
    series = [make_obs(i, collected=1000 - 10 * i) for i in range(4)]
    analysis = run(series)
    assert analysis.findings == ()


# ---------------------------------------------------------------------------
# 4. Persistent discrepancy
# ---------------------------------------------------------------------------
def test_persistent_discrepancy_over_configured_window():
    thresholds = DiscrepancyThresholds(persist_windows=3)
    series = [make_obs(i, stored=900) for i in range(4)]
    finding = run(series, thresholds).findings[0]
    assert finding.persistent is True
    assert finding.max_consecutive_windows == 4
    assert finding.window_count == 4
    assert "persistent_run" in finding.reasons
    assert any(item.kind == "persistent_discrepancy" for item in finding.evidence)


def test_not_persistent_below_configured_window():
    thresholds = DiscrepancyThresholds(persist_windows=3)
    finding = run([make_obs(i, stored=900) for i in range(2)], thresholds).findings[0]
    assert finding.persistent is False
    assert finding.consecutive_windows == 2


def test_persist_window_is_configurable():
    series = [make_obs(0, stored=900), make_obs(1, stored=900)]
    assert run(series, DiscrepancyThresholds(persist_windows=2)).findings[0].persistent is True
    assert run(series, DiscrepancyThresholds(persist_windows=5)).findings[0].persistent is False


# ---------------------------------------------------------------------------
# 5. Multiple independent sources
# ---------------------------------------------------------------------------
def test_multiple_sources_are_analysed_independently():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(
        make_obs(0, source="orders-api", collected=900, transmitted=900, processed=900, stored=900)
    )
    tracker.record(make_obs(0, source="billing-api"))
    result = tracker.evaluate(now=T0 + timedelta(minutes=2))

    assert len(result.analyses) == 2
    assert len(result.new_incidents) == 1
    assert result.new_incidents[0].source_id == "orders-api"
    by_source = {analysis.source_id: analysis for analysis in result.analyses}
    assert by_source["billing-api"].findings == ()
    assert by_source["orders-api"].findings[0].missing_total == 100


# ---------------------------------------------------------------------------
# 6. Delayed events
# ---------------------------------------------------------------------------
def test_late_window_is_only_suspected():
    window = analyze_window(
        make_obs(0, collected=800, received_at=T0 + timedelta(minutes=30)), DEFINITION
    )
    assert window.state == "suspected"
    assert window.location_certain is False
    assert any(item.kind == "late_arrival" for item in window.evidence)
    result = window.transition("entry", "collector")
    assert result is not None
    assert "late_arrival" in result.reasons


def test_delayed_delivery_does_not_confirm_an_incident_state():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(make_obs(0, collected=800, received_at=T0 + timedelta(minutes=30)))
    result = tracker.evaluate(now=T0 + timedelta(minutes=31))
    assert result.new_incidents[0].state == "suspected"


def test_pending_events_are_not_reported_as_loss():
    window = analyze_window(make_obs(stored=900, pending=100), DEFINITION)
    assert window.state == "consistent"
    assert window.missing_total == 0
    assert any(item.kind == "pending_in_flight" for item in window.evidence)
    assert run([make_obs(stored=900, pending=100)]).findings == ()


def test_partially_pending_gap_is_suspected_not_confirmed():
    window = analyze_window(make_obs(stored=800, pending=50), DEFINITION)
    stored = window.transition("processor", "storage")
    assert stored is not None
    assert stored.state == "suspected"
    assert stored.missing == 200
    assert stored.unexplained_missing == 150
    assert "pending_in_flight" in stored.reasons


# ---------------------------------------------------------------------------
# 7. Out-of-order delivery
# ---------------------------------------------------------------------------
def test_out_of_order_delivery_still_analysed_in_time_order():
    series = [make_obs(2, stored=900), make_obs(0), make_obs(1)]
    analysis = run(series)
    assert analysis.out_of_order_windows >= 1
    assert analysis.latest is not None
    assert analysis.latest.window_start == T0 + timedelta(seconds=WINDOW * 2)
    finding = analysis.findings[0]
    assert finding.first_seen == T0 + timedelta(seconds=WINDOW * 2)
    assert "out_of_order_delivery" in finding.reasons


def test_out_of_order_without_gap_creates_no_finding():
    analysis = run([make_obs(1), make_obs(0)])
    assert analysis.findings == ()
    assert analysis.windows[0].window_start == T0


# ---------------------------------------------------------------------------
# 8. Duplicate and retried events
# ---------------------------------------------------------------------------
def test_duplicate_inflation_is_not_loss():
    window = analyze_window(make_obs(stored=1100), DEFINITION)
    stored = window.transition("processor", "storage")
    assert stored is not None
    assert stored.state == "suspected"
    assert stored.missing == 0
    assert stored.duplicate_count == 100
    assert window.missing_total == 0
    assert run([make_obs(stored=1100)]).findings == ()


def test_declared_duplicates_within_tolerance_stay_consistent():
    window = analyze_window(make_obs(stored=1040, duplicates=40), DEFINITION)
    stored = window.transition("processor", "storage")
    assert stored is not None
    assert stored.state == "consistent"
    assert stored.duplicate_count == 40


def test_retried_window_is_merged_and_creates_one_incident():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(make_obs(0, collected=900))
    first = tracker.evaluate(now=T0 + timedelta(minutes=1))
    tracker.record(make_obs(0, collected=900))  # re-delivery of the same window
    second = tracker.evaluate(now=T0 + timedelta(minutes=2))
    assert len(first.new_incidents) == 1
    assert second.new_incidents == ()
    assert second.recovered_incidents == ()
    assert len(tracker.open_incidents()) == 1
    assert tracker.open_incidents()[0].occurrence_count == 1


# ---------------------------------------------------------------------------
# 9. Batching / timing differences
# ---------------------------------------------------------------------------
def test_open_window_is_not_confirmed():
    window = analyze_window(make_obs(0, processed=700, is_final=False), DEFINITION)
    assert window.state == "suspected"
    assert "window_not_final" in window.transitions[2].reasons


def test_closed_window_beyond_grace_is_confirmed():
    window = analyze_window(make_obs(0, processed=700), DEFINITION)
    assert window.state == "confirmed"
    assert window.location_certain is True


# ---------------------------------------------------------------------------
# 10. Low-volume pipelines
# ---------------------------------------------------------------------------
def test_low_volume_gap_below_absolute_limit_is_silent():
    window = analyze_window(
        make_obs(generated=50, collected=46, transmitted=46, processed=46, stored=46), DEFINITION
    )
    collector = window.transition("entry", "collector")
    assert collector is not None
    assert collector.state == "consistent"
    assert collector.threshold_applied == "absolute"
    assert window.state == "consistent"


def test_low_volume_gap_needs_corroboration():
    low = {"generated": 50, "collected": 30, "transmitted": 30, "processed": 30, "stored": 30}
    first = analyze_window(make_obs(0, **low), DEFINITION)
    assert first.state == "suspected"
    analysis = run([make_obs(i, **low) for i in range(2)])
    finding = analysis.findings[0]
    assert finding.state == "confirmed"
    assert "low_volume_corroborated" in finding.reasons
    assert finding.missing_total == 40


def test_no_traffic_window_is_consistent():
    window = analyze_window(
        make_obs(generated=0, collected=0, transmitted=0, processed=0, stored=0), DEFINITION
    )
    assert window.state == "consistent"


# ---------------------------------------------------------------------------
# 11. Recovery
# ---------------------------------------------------------------------------
def test_recovery_after_discrepancy():
    thresholds = DiscrepancyThresholds(recovery_windows=2)
    series = [
        make_obs(0, collected=900),
        make_obs(1, collected=900),
        make_obs(2),
        make_obs(3),
    ]
    finding = run(series, thresholds).findings[0]
    assert finding.recovered is True
    assert finding.recovery_windows == 2
    assert finding.recovery_status == "recovered"
    assert finding.recovered_at == T0 + timedelta(seconds=WINDOW * 3)
    assert any(item.kind == "recovery" for item in finding.evidence)


def test_single_clean_window_is_still_recovering():
    finding = run([make_obs(0, collected=900), make_obs(1)]).findings[0]
    assert finding.recovered is False
    assert finding.recovery_windows == 1
    assert finding.recovery_status == "recovering"


def test_tracker_closes_incident_on_recovery():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(make_obs(0, collected=900))
    opened = tracker.evaluate(now=T0 + timedelta(minutes=1))
    incident_id = opened.new_incidents[0].id

    tracker.record(make_obs(1))
    tracker.record(make_obs(2))
    result = tracker.evaluate(now=T0 + timedelta(minutes=4))

    assert len(result.recovered_incidents) == 1
    assert result.recovered_incidents[0].id == incident_id
    assert result.recovered_incidents[0].status == "recovered"
    assert result.open_incidents == ()
    assert tracker.list_incidents()[0].status == "recovered"


def test_recovery_is_not_assumed_when_telemetry_disappears():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(make_obs(0, collected=900))
    tracker.evaluate(now=T0 + timedelta(minutes=1))

    tracker.record(make_obs(1, omit=("collected",)))
    result = tracker.evaluate(now=T0 + timedelta(minutes=2))
    assert result.recovered_incidents == ()
    assert len(tracker.open_incidents()) == 1
    assert tracker.open_incidents()[0].recovery_status == "unverified"


# ---------------------------------------------------------------------------
# 12. Insufficient telemetry
# ---------------------------------------------------------------------------
def test_missing_stage_count_is_insufficient_not_free():
    window = analyze_window(make_obs(omit=("transmitted",)), DEFINITION)
    assert window.state == "insufficient"
    assert window.first_discrepancy_stage is None
    missing = window.transitions[1]
    assert missing.state == "insufficient"
    assert "stage_count_missing:transmitted" in missing.reasons
    assert any(item.kind == "insufficient_telemetry" for item in window.evidence)
    assert run([make_obs(omit=("transmitted",))]).findings == ()


def test_missing_entry_count_prevents_first_stage_claim():
    window = analyze_window(
        make_obs(omit=("generated",), collected=900, transmitted=800), DEFINITION
    )
    entry = window.transition("entry", "collector")
    assert entry is not None
    assert entry.state == "insufficient"
    # A gap is still visible downstream, but the exact place of loss cannot be
    # located while the entry count is missing.
    assert window.state == "confirmed"
    assert window.first_discrepancy_stage == "transmitter"
    assert window.location_certain is False


def test_empty_pipeline_has_no_findings():
    analysis = run([])
    assert analysis.windows == ()
    assert analysis.findings == ()
    assert analysis.latest is None


# ---------------------------------------------------------------------------
# 13. Incident deduplication
# ---------------------------------------------------------------------------
def test_incident_is_updated_not_duplicated():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(make_obs(0, stored=900))
    first = tracker.evaluate(now=T0 + timedelta(minutes=1))
    incident_id = first.new_incidents[0].id

    tracker.record(make_obs(1, stored=900))
    second = tracker.evaluate(now=T0 + timedelta(minutes=2))

    assert second.new_incidents == ()
    assert len(second.updated_incidents) == 1
    assert second.updated_incidents[0].id == incident_id
    assert second.updated_incidents[0].revision == 2
    assert second.updated_incidents[0].occurrence_count == 2
    assert len(tracker.list_incidents()) == 1


def test_incident_identity_is_per_transition_and_source():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(make_obs(0, source="a", collected=900))
    tracker.record(make_obs(0, source="b", stored=900))
    result = tracker.evaluate(now=T0 + timedelta(minutes=1))
    assert len({incident.dedup_key for incident in result.new_incidents}) == 2
    assert {incident.to_stage for incident in result.new_incidents} == {"collector", "storage"}


def test_new_loss_run_after_recovery_opens_a_new_incident():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(make_obs(0, collected=900))
    first = tracker.evaluate(now=T0 + timedelta(minutes=1))
    tracker.record(make_obs(1))
    tracker.record(make_obs(2))
    tracker.evaluate(now=T0 + timedelta(minutes=3))

    tracker.record(make_obs(3, collected=900))
    again = tracker.evaluate(now=T0 + timedelta(minutes=4))
    assert len(again.new_incidents) == 1
    assert again.new_incidents[0].id != first.new_incidents[0].id


# ---------------------------------------------------------------------------
# 14. Configurable thresholds
# ---------------------------------------------------------------------------
def test_loss_threshold_is_configurable():
    observation = make_obs(collected=940)  # 60 missing = 6%
    default = analyze_window(observation, DEFINITION)
    assert default.state == "confirmed"
    loose = analyze_window(observation, DEFINITION, DiscrepancyThresholds(loss_threshold_pct=0.10))
    assert loose.state == "consistent"
    boundary = analyze_window(make_obs(collected=950), DEFINITION)
    assert boundary.state == "consistent"  # exactly 5% never fires (strict >)


def test_min_volume_switches_to_absolute_rule():
    observation = make_obs(generated=50, collected=42)  # 8 missing, 16%
    default = analyze_window(observation, DEFINITION)
    absolute = default.transition("entry", "collector")
    assert absolute is not None
    assert absolute.threshold_applied == "absolute"
    assert absolute.state == "suspected"  # one low-volume window is not proof
    high_volume = analyze_window(
        observation, DEFINITION, DiscrepancyThresholds(min_volume_threshold=10)
    )
    percentage = high_volume.transition("entry", "collector")
    assert percentage is not None
    assert percentage.threshold_applied == "percentage"
    assert percentage.state == "confirmed"


def test_invalid_threshold_is_rejected():
    with pytest.raises(ValueError):
        DiscrepancyThresholds(loss_threshold_pct=1.5)
    with pytest.raises(ValueError):
        DiscrepancyThresholds(window_seconds=0)
