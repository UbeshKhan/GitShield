"""CP-15 finalization tests: contract boundaries and multi-pipeline isolation.

These complement the two main suites. They lock down the assumptions that
must hold when CP-15 is integrated with the frozen LogGuard contract.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import get_args
from uuid import UUID, uuid4

from app.logguard.detection.discrepancy import (
    DiscrepancyTracker,
    PipelineDefinition,
    WindowObservation,
    analyze_series,
    observation_from_batch,
    to_detection_evidence,
    to_incident,
)
from app.logguard.detection.discrepancy.views import view_for_window
from app.logguard.models.detection import EvidenceType
from app.logguard.models.telemetry import TelemetryBatch

PIPELINE_A = UUID("550e8400-e29b-41d4-a716-446655440015")
PIPELINE_B = UUID("550e8400-e29b-41d4-a716-446655440016")
T0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)

#: The frozen 10-value taxonomy CP-15 was written against. CP-15 must only use
#: these types and must not remove any of them. Other features may extend the
#: Literal with additional types (CP-14 does), so this is a subset check.
BASE_EVIDENCE_TYPES = {
    "collection_loss",
    "transmission_loss",
    "processing_loss",
    "intentional_filtering",
    "processing_delay",
    "dead_letter",
    "duplicate_inflation",
    "counter_reset",
    "out_of_order",
    "multi_stage_loss",
}


def observation(
    *,
    pipeline_id: UUID = PIPELINE_A,
    offset: int = 0,
    source: str = "app-1",
    collected: int = 1000,
) -> WindowObservation:
    start = T0 + timedelta(seconds=60 * offset)
    return WindowObservation(
        pipeline_id=pipeline_id,
        source_id=source,
        window_start=start,
        window_end=start + timedelta(seconds=60),
        counts={
            "generated": 1000,
            "collected": collected,
            "transmitted": collected,
            "processed": collected,
            "stored": collected,
        },
    )


def test_evidence_types_stay_inside_the_frozen_taxonomy():
    frozen = set(get_args(EvidenceType))
    assert BASE_EVIDENCE_TYPES <= frozen  # the original types are intact

    tracker = DiscrepancyTracker(PipelineDefinition(pipeline_id=PIPELINE_A))
    tracker.record(observation(collected=900))
    result = tracker.evaluate(now=T0 + timedelta(minutes=1))
    converted = [
        to_detection_evidence(
            evidence,
            result.new_incidents[0].id,
            definition=PipelineDefinition(pipeline_id=PIPELINE_A),
        )
        for evidence in result.new_incidents[0].evidence
    ]
    used = {item.type for item in converted if item is not None}
    assert used
    assert used <= frozen


def test_finding_stage_always_matches_its_own_transition():
    window = WindowObservation(
        pipeline_id=PIPELINE_A,
        source_id="app-1",
        window_start=T0,
        window_end=T0 + timedelta(seconds=60),
        counts={
            "generated": 1000,
            "collected": 900,
            "transmitted": 800,
            "processed": 800,
            "stored": 800,
        },
    )
    findings = analyze_series([window], PipelineDefinition(pipeline_id=PIPELINE_A)).findings
    by_stage = {finding.to_stage: finding for finding in findings}
    assert set(by_stage) == {"collector", "transmitter"}
    assert by_stage["collector"].first_discrepancy_stage == "collector"
    assert by_stage["collector"].location_certain is True
    assert by_stage["transmitter"].first_discrepancy_stage == "transmitter"
    # The upstream stage is already losing, so the later location is unproven.
    assert by_stage["transmitter"].location_certain is False


def test_multiple_pipelines_are_isolated():
    tracker_a = DiscrepancyTracker(PipelineDefinition(pipeline_id=PIPELINE_A))
    tracker_b = DiscrepancyTracker(PipelineDefinition(pipeline_id=PIPELINE_B))
    tracker_a.record(observation(pipeline_id=PIPELINE_A, collected=900))
    tracker_b.record(observation(pipeline_id=PIPELINE_B))

    result_a = tracker_a.evaluate(now=T0 + timedelta(minutes=1))
    result_b = tracker_b.evaluate(now=T0 + timedelta(minutes=1))

    assert len(result_a.new_incidents) == 1
    assert result_a.new_incidents[0].pipeline_id == PIPELINE_A
    assert result_b.new_incidents == ()
    assert result_b.analyses[0].findings == ()


def test_tracker_rejects_a_foreign_pipeline():
    tracker = DiscrepancyTracker(PipelineDefinition(pipeline_id=PIPELINE_A))
    try:
        tracker.record(observation(pipeline_id=PIPELINE_B, collected=900))
    except ValueError:
        return
    raise AssertionError("expected ValueError for a foreign pipeline")


def test_view_prefers_the_open_incident_after_recovery_and_relapse():
    tracker = DiscrepancyTracker(PipelineDefinition(pipeline_id=PIPELINE_A))
    tracker.record(observation(collected=900))
    first = tracker.evaluate(now=T0 + timedelta(minutes=1))
    tracker.record(observation(offset=1))
    tracker.record(observation(offset=2))
    tracker.evaluate(now=T0 + timedelta(minutes=3))
    tracker.record(observation(offset=3, collected=900))
    relapse = tracker.evaluate(now=T0 + timedelta(minutes=4))

    open_id = relapse.new_incidents[0].id
    assert open_id != first.new_incidents[0].id
    view = view_for_window(tracker.list_analyses()[0], tracker.list_incidents())
    assert view.incident_id == str(open_id)
    assert view.recovery_status != "recovered"


def test_recovered_incident_projects_to_frozen_closed_status():
    tracker = DiscrepancyTracker(PipelineDefinition(pipeline_id=PIPELINE_A))
    tracker.record(observation(collected=900))
    tracker.evaluate(now=T0 + timedelta(minutes=1))
    tracker.record(observation(offset=1))
    tracker.record(observation(offset=2))
    closed = tracker.evaluate(now=T0 + timedelta(minutes=3)).recovered_incidents[0]

    frozen = to_incident(
        closed, batch_id=uuid4(), definition=PipelineDefinition(pipeline_id=PIPELINE_A)
    )
    assert frozen is not None
    assert frozen.status == "closed"


def test_batch_without_window_metadata_is_one_window():
    first = TelemetryBatch(
        batch_id=uuid4(),
        ingestion_time=T0,
        events=[],
        source="synthetic",
        source_id="app-1",
        metadata={"stage_counts": {"generated": 1000, "collected": 1000}},
    )
    second = TelemetryBatch(
        batch_id=uuid4(),
        ingestion_time=T0 + timedelta(minutes=1),
        events=[],
        source="synthetic",
        source_id="app-1",
        metadata={"stage_counts": {"generated": 1000, "collected": 1000}},
    )
    obs_a = observation_from_batch(first, pipeline_id=PIPELINE_A)
    obs_b = observation_from_batch(second, pipeline_id=PIPELINE_A)
    assert obs_a.window_start == obs_a.window_end == T0
    assert obs_b.window_start > obs_a.window_start
    assert obs_a.key != obs_b.key


def test_duplicate_batch_delivery_updates_one_incident():
    tracker = DiscrepancyTracker(PipelineDefinition(pipeline_id=PIPELINE_A))
    tracker.record(observation(collected=900))
    first = tracker.evaluate(now=T0 + timedelta(minutes=1))
    # A retry that reports a corrected (higher) collector count for the same
    # window: the merge keeps the max and the incident stays single.
    tracker.record(observation(collected=950))
    second = tracker.evaluate(now=T0 + timedelta(minutes=2))
    assert len(first.new_incidents) == 1
    assert second.new_incidents == ()
    assert len(tracker.list_incidents()) == 1
    assert tracker.list_incidents()[0].occurrence_count == 1
