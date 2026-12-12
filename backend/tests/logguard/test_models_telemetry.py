"""Model validation tests — telemetry / collector / scenario scope (Person 1).

Covers matrix §5.1 TC-MODEL cases 01, 02, 03, 06, 07, 08, 09, 13, 14 plus a
smoke construction of all nine classes.
"""
import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.logguard.models.collector import Collector
from app.logguard.models.detection import DetectionEvidence
from app.logguard.models.incident import Incident, RootCauseExplanation
from app.logguard.models.pipeline import Pipeline, PipelineStage
from app.logguard.models.telemetry import SimulationScenario, TelemetryBatch, TelemetryEvent


def _uuid() -> "uuid.UUID":
    return uuid.uuid4()


def _dt() -> datetime:
    return datetime(2026, 12, 11, 18, 0, 0, 0, tzinfo=timezone.utc)


def _event(**overrides) -> TelemetryEvent:
    base = dict(
        event_id=_uuid(),
        stage="collector",
        timestamp=_dt(),
        payload={"level": "INFO", "message": "x"},
        status="processed",
    )
    base.update(overrides)
    return TelemetryEvent(**base)


def test_tc_model_01_batch_missing_batch_id():
    with pytest.raises(ValidationError) as exc_info:
        TelemetryBatch(
            ingestion_time=_dt(),
            events=[_event()],
            source="simulator",
            source_id="sim-1",
        )
    assert "batch_id" in exc_info.value.errors()[0]["loc"]


def test_tc_model_02_event_invalid_status():
    with pytest.raises(ValidationError):
        _event(status="pending")


def test_tc_model_03_event_error_default():
    ev = _event()
    assert ev.error is None


def test_tc_model_06_collector_port_bounds():
    for bad_port in (0, 70000):
        with pytest.raises(ValidationError):
            Collector(
                id=_uuid(),
                name="c",
                type="vector",
                host="10.0.0.5",
                port=bad_port,
                metrics_endpoint="http://10.0.0.5:9598/",
            )


def test_tc_model_07_collector_invalid_type():
    with pytest.raises(ValidationError):
        Collector(
            id=_uuid(),
            name="c",
            type="prometheus",
            host="10.0.0.5",
            port=9598,
            metrics_endpoint="http://10.0.0.5:9598/",
        )


def test_tc_model_08_scenario_loss_key_not_stage():
    with pytest.raises(ValidationError):
        SimulationScenario(
            name="s",
            description="d",
            stages=[PipelineStage(name="collector"), PipelineStage(name="transmitter")],
            loss_patterns={"queue": 0.1},
        )


def test_tc_model_09_scenario_negative_delay():
    with pytest.raises(ValidationError):
        SimulationScenario(
            name="s",
            description="d",
            stages=[PipelineStage(name="collector")],
            loss_patterns={},
            delay=-5,
        )


def test_tc_model_13_batch_metadata_default():
    batch = TelemetryBatch(
        batch_id=_uuid(),
        ingestion_time=_dt(),
        events=[_event()],
        source="simulator",
        source_id="sim-1",
    )
    assert batch.metadata is None


def test_tc_model_14_ms_precision_datetime():
    ev = _event(timestamp="2026-12-11T18:00:00.123Z")
    assert ev.timestamp.microsecond == 123000
    # 'Z' is parsed as tz-aware UTC — do NOT assert naive
    assert ev.timestamp.tzinfo is not None


def test_smoke_construct_all_nine_classes():
    stage = PipelineStage(name="collector")
    pipeline = Pipeline(
        id=_uuid(),
        name="p",
        stages=[PipelineStage(name="collector"), PipelineStage(name="transmitter")],
        created_at=_dt(),
        updated_at=_dt(),
    )
    event = _event()
    batch = TelemetryBatch(
        batch_id=_uuid(),
        ingestion_time=_dt(),
        events=[event],
        source="simulator",
        source_id="sim-1",
    )
    evidence = DetectionEvidence(
        id=_uuid(),
        incident_id=_uuid(),
        type="collection_loss",
        description="100 of 1000 missing at collector",
        metrics={"stage": "collector", "expected": 1000, "actual": 900},
        timestamp=_dt(),
    )
    explanation = RootCauseExplanation(
        id=_uuid(),
        incident_id=_uuid(),
        title="t",
        body="b",
        confidence=0.5,
        evidence_ids=[evidence.id],
        created_at=_dt(),
    )
    incident = Incident(
        id=_uuid(),
        pipeline_id=pipeline.id,
        batch_id=batch.batch_id,
        detected_at=_dt(),
        status="open",
        evidence=[evidence],
        priority="high",
    )
    collector = Collector(
        id=_uuid(),
        name="c",
        type="vector",
        host="10.0.0.5",
        port=9598,
        metrics_endpoint="http://10.0.0.5:9598/",
    )
    scenario = SimulationScenario(
        name="s",
        description="d",
        stages=[PipelineStage(name="collector"), PipelineStage(name="transmitter")],
        loss_patterns={"collector": 0.1},
    )
    for obj in (stage, pipeline, event, batch, evidence, explanation, incident, collector, scenario):
        assert obj is not None
