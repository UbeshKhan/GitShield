"""CP-15 adapter, view and API tests.

Verifies that the isolated discrepancy feature can be plugged into the frozen
LogGuard contract without changing it: batch -> observation, evidence -> frozen
`DetectionEvidence`, incident -> frozen `Incident`, and the read-only router
the dashboard will call.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from app.logguard.detection.discrepancy import (
    DiscrepancyEvidence,
    DiscrepancyThresholds,
    DiscrepancyTracker,
    PipelineDefinition,
    WindowObservation,
    analyze_series,
    analyze_window,
    build_router,
    observation_from_batch,
    to_detection_evidence,
    to_incident,
)
from app.logguard.detection.discrepancy.views import view_for_window
from app.logguard.models.telemetry import TelemetryBatch, TelemetryEvent
from fastapi import FastAPI
from fastapi.testclient import TestClient

PIPELINE_ID = UUID("550e8400-e29b-41d4-a716-446655440015")
DEFINITION = PipelineDefinition(pipeline_id=PIPELINE_ID)
T0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def observation(collected: int = 1000, *, omit: tuple[str, ...] = ()) -> WindowObservation:
    counts = {
        "generated": 1000,
        "collected": collected,
        "transmitted": collected,
        "processed": collected,
        "stored": collected,
    }
    for key in omit:
        counts.pop(key, None)
    return WindowObservation(
        pipeline_id=PIPELINE_ID,
        source_id="app-1",
        window_start=T0,
        window_end=T0 + timedelta(seconds=60),
        counts=counts,
    )


# ---------------------------------------------------------------------------
# Batch -> window observation
# ---------------------------------------------------------------------------
def test_observation_from_batch_uses_authoritative_stage_counts():
    batch = TelemetryBatch(
        batch_id=uuid4(),
        ingestion_time=T0,
        events=[],
        source="synthetic",
        source_id="app-1",
        metadata={"stage_counts": {"generated": 1000, "collected": 900, "transmitted": 900}},
    )
    window = observation_from_batch(batch, pipeline_id=PIPELINE_ID)
    assert window.pipeline_id == PIPELINE_ID
    assert window.source_id == "app-1"
    assert window.window_start == T0
    assert window.counts["collected"] == 900
    assert window.is_final is True


def test_observation_from_batch_honours_window_metadata():
    batch = TelemetryBatch(
        batch_id=uuid4(),
        ingestion_time=T0,
        events=[],
        source="vector",
        source_id="vector-1",
        metadata={
            "stage_counts": {"generated": 10, "collected": 10},
            "window_start": "2026-01-01T11:59:00+00:00",
            "window_end": "2026-01-01T12:00:00+00:00",
            "received_at": "2026-01-01T12:00:30+00:00",
            "window_final": False,
        },
    )
    window = observation_from_batch(batch, pipeline_id=PIPELINE_ID)
    assert window.window_start.minute == 59
    assert window.window_end.minute == 0
    assert window.is_final is False
    assert window.is_late(DiscrepancyThresholds()) is False


def test_observation_from_batch_derives_counts_when_metadata_is_absent():
    event = dict(event_id=uuid4(), timestamp=T0, payload={}, status="received")
    batch = TelemetryBatch(
        batch_id=uuid4(),
        ingestion_time=T0,
        events=[
            TelemetryEvent(stage="collector", **event),
            TelemetryEvent(stage="collector", **event),
            TelemetryEvent(stage="storage", **event),
        ],
        source="synthetic",
        source_id="app-2",
    )
    window = observation_from_batch(batch, pipeline_id=PIPELINE_ID)
    assert window.counts["collected"] == 2
    assert window.counts["stored"] == 1
    assert window.counts["generated"] == 2  # derived, never invented


# ---------------------------------------------------------------------------
# Evidence adapter (frozen taxonomy)
# ---------------------------------------------------------------------------
def test_gap_evidence_maps_to_the_frozen_loss_taxonomy():
    analysis = analyze_series([observation(900)], DEFINITION)
    finding = analysis.findings[0]
    gap = next(item for item in finding.evidence if item.kind == "stage_count_gap")
    incident_id = uuid4()
    converted = to_detection_evidence(gap, incident_id, definition=DEFINITION)
    assert converted is not None
    assert converted.type == "collection_loss"
    assert converted.incident_id == incident_id
    assert converted.metrics["unexplained_count"] == 100
    assert converted.metrics["discrepancy_evidence_kind"] == "stage_count_gap"


def test_processing_gap_maps_to_processing_loss():
    counts = {
        "generated": 1000,
        "collected": 1000,
        "transmitted": 1000,
        "processed": 900,
        "stored": 900,
    }
    window = WindowObservation(
        pipeline_id=PIPELINE_ID,
        source_id="app-1",
        window_start=T0,
        window_end=T0 + timedelta(seconds=60),
        counts=counts,
    )
    finding = analyze_series([window], DEFINITION).findings[0]
    gap = next(item for item in finding.evidence if item.kind == "stage_count_gap")
    converted = to_detection_evidence(gap, uuid4(), definition=DEFINITION)
    assert converted is not None
    assert converted.type == "processing_loss"


def test_unrepresentable_evidence_is_not_fabricated():
    evidence = DiscrepancyEvidence(
        kind="insufficient_telemetry",
        description="no count",
        metrics={},
        timestamp=T0,
    )
    assert to_detection_evidence(evidence, uuid4(), definition=DEFINITION) is None
    recovery = DiscrepancyEvidence(
        kind="recovery", description="recovered", metrics={}, timestamp=T0
    )
    assert to_detection_evidence(recovery, uuid4(), definition=DEFINITION) is None


# ---------------------------------------------------------------------------
# Incident adapter (frozen model)
# ---------------------------------------------------------------------------
def test_incident_projects_onto_the_frozen_model():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(observation(900))
    result = tracker.evaluate(now=T0 + timedelta(minutes=1))
    batch_id = uuid4()
    incident = to_incident(result.new_incidents[0], batch_id=batch_id, definition=DEFINITION)
    assert incident is not None
    assert incident.batch_id == batch_id
    assert incident.pipeline_id == PIPELINE_ID
    assert incident.status == "open"
    assert incident.priority == "critical"
    assert incident.created_by == "system:pipeline-discrepancy"
    assert incident.evidence
    assert incident.evidence[0].type in {
        "collection_loss",
        "transmission_loss",
        "processing_loss",
    }


def test_incident_adapter_requires_mappable_evidence():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(observation(900))
    result = tracker.evaluate(now=T0 + timedelta(minutes=1))
    incident = result.new_incidents[0].__dict__
    stripped = type(result.new_incidents[0])(**{**incident, "evidence": ()})
    assert to_incident(stripped, batch_id=uuid4(), definition=DEFINITION) is None


# ---------------------------------------------------------------------------
# UI view model
# ---------------------------------------------------------------------------
def test_view_exposes_everything_the_dashboard_needs():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(observation(900))
    tracker.evaluate(now=T0 + timedelta(minutes=1))
    analysis = tracker.list_analyses()[0]
    view = view_for_window(analysis, tracker.list_incidents())

    assert view.source_id == "app-1"
    assert view.discrepancy_pct == 0.10
    assert view.first_discrepancy_stage == "collector"
    assert view.location_certain is True
    assert view.priority == "critical"
    assert view.recovery_status == "not_recovered"
    stages = {stage.stage: stage for stage in view.stages}
    assert stages["collector"].expected == 1000
    assert stages["collector"].observed == 900
    assert stages["collector"].state == "confirmed"
    assert any(item.kind == "stage_count_gap" for item in view.evidence)


def test_view_reports_insufficient_telemetry_honestly():
    analysis = analyze_series([observation(omit=("transmitted",))], DEFINITION)
    view = view_for_window(analysis)
    assert view.state == "insufficient"
    assert view.first_discrepancy_stage is None
    assert view.missing_total == 0


# ---------------------------------------------------------------------------
# Read-only API
# ---------------------------------------------------------------------------
def test_router_serves_views_incidents_and_sources():
    tracker = DiscrepancyTracker(DEFINITION)
    tracker.record(observation(900))
    tracker.evaluate(now=T0 + timedelta(minutes=1))

    app = FastAPI()
    app.include_router(build_router(tracker), prefix="/api/v1")
    client = TestClient(app)

    views = client.get("/api/v1/pipeline-discrepancies")
    assert views.status_code == 200
    body = views.json()
    assert len(body) == 1
    assert body[0]["source_id"] == "app-1"
    assert body[0]["stages"][0]["stage"] == "collector"

    incidents = client.get("/api/v1/pipeline-discrepancies/incidents")
    assert incidents.status_code == 200
    assert incidents.json()[0]["priority"] == "critical"

    source = client.get("/api/v1/pipeline-discrepancies/sources/app-1")
    assert source.status_code == 200
    assert source.json()["first_discrepancy_stage"] == "collector"

    unknown = client.get("/api/v1/pipeline-discrepancies/sources/missing")
    assert unknown.status_code == 200
    assert unknown.json() is None


def test_window_analysis_rejects_a_foreign_pipeline():
    foreign = WindowObservation(
        pipeline_id=uuid4(),
        source_id="app-1",
        window_start=T0,
        window_end=T0,
        counts={"generated": 1, "collected": 1},
    )
    try:
        analyze_window(foreign, DEFINITION)
    except ValueError:
        return
    raise AssertionError("expected ValueError for a foreign pipeline")
