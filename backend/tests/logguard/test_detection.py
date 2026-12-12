"""Detection tests (Person 2): matrix TC-DET-00...10 + boundary companions.

Runs the frozen simulator scenarios (matrix §3) through the detection
engine and asserts evidence type, priority, metrics, and false-positive
prevention exactly as specified in matrix §5.2.
"""
from __future__ import annotations

from uuid import UUID

import pytest

from app.logguard.detection.engine import detect
from app.logguard.detection.thresholds import DetectionThresholds
from app.logguard.ingestion.scenarios import SCENARIOS
from app.logguard.ingestion.simulator import generate_batch

PIPELINE_ID = UUID("550e8400-e29b-41d4-a716-446655440010")


def _run(name: str, thresholds: DetectionThresholds | None = None):
    scenario, _ = SCENARIOS[name]
    batch = generate_batch(scenario)
    return detect(batch, PIPELINE_ID, thresholds)


def _types(result) -> list[str]:
    return [e.type for e in result.evidence]


def _by_type(result, evidence_type: str):
    return [e for e in result.evidence if e.type == evidence_type]


# TC-DET-00 Normal
def test_tc_det_00_normal_silent():
    result = _run("normal_baseline")
    assert result.incidents == []
    assert result.evidence == []


# TC-DET-01 S1 collection loss 10%
def test_tc_det_01_collection_loss():
    result = _run("collector_loss")
    assert len(result.incidents) == 1
    ev = result.evidence[0]
    assert ev.type == "collection_loss"
    assert ev.metrics["unexplained_count"] == 100
    assert ev.metrics["threshold_applied"] == "percentage"
    assert result.incidents[0].priority == "critical"
    assert result.incidents[0].status == "open"


# TC-DET-02 S2 intentional filtering — no processing_loss
def test_tc_det_02_intentional_filtering():
    result = _run("intentional_filtering")
    assert _types(result) == ["intentional_filtering"]
    assert result.incidents[0].priority == "medium"
    assert "processing_loss" not in _types(result)


# TC-DET-03 S3 processing delay
def test_tc_det_03_processing_delay():
    result = _run("processing_delay")
    assert _types(result) == ["processing_delay"]
    assert result.evidence[0].metrics["delay_ms"] == 300
    assert result.incidents[0].priority == "medium"


# TC-DET-04 S4 dead letter 5%
def test_tc_det_04_dead_letter():
    result = _run("dead_letter_queue")
    assert _types(result) == ["dead_letter"]
    assert result.evidence[0].metrics["dead_letter_count"] == 50
    assert result.incidents[0].priority == "medium"
    assert "processing_loss" not in _types(result)


# TC-DET-04B S4 variant: 15% DLQ -> high
def test_tc_det_04b_dead_letter_high():
    scenario, _ = SCENARIOS["dead_letter_queue"]
    scenario = scenario.model_copy(update={"dead_letter_rate": 0.15})
    batch = generate_batch(scenario)
    result = detect(batch, PIPELINE_ID)
    assert _types(result) == ["dead_letter"]
    assert result.incidents[0].priority == "high"


# TC-DET-04C S4 variant: 50 DLQ + 60 unexplained -> both fire
def test_tc_det_04c_dead_letter_plus_loss():
    scenario, _ = SCENARIOS["dead_letter_queue"]
    scenario = scenario.model_copy(
        update={"dead_letter_rate": 0.05, "loss_patterns": {"processor": 0.06}}
    )
    batch = generate_batch(scenario)
    # Processor loses 60 (940 survive); 5% of survivors (47) go to DLQ,
    # so stored = 893. Unexplained at processed->stored = 47 - 47 = 0, but
    # the processor loss itself is unexplained: transmitted 1000 -> processed
    # 940, raw 60, minus DLQ 47 = 13... The matrix variant instead keeps
    # stored at 890 (50 DLQ + 60 missing of 1000): build that batch directly.
    counts = dict(batch.metadata["stage_counts"])
    counts["processed"] = 1000
    counts["stored"] = 890
    batch = batch.model_copy(update={"metadata": {**batch.metadata, "stage_counts": counts}})
    result = detect(batch, PIPELINE_ID)
    assert "dead_letter" in _types(result)
    assert "processing_loss" in _types(result)


# TC-DET-05 S5 duplicate inflation
def test_tc_det_05_duplicate_inflation():
    result = _run("duplicate_inflation")
    assert _types(result) == ["duplicate_inflation"]
    assert result.evidence[0].metrics["duplicate_count"] == 70
    assert result.incidents[0].priority == "low"


# TC-DET-06 S6 counter reset
def test_tc_det_06_counter_reset():
    result = _run("counter_reset")
    assert _types(result) == ["counter_reset"]
    assert result.evidence[0].metrics["previous_counter"] == 1000
    assert result.evidence[0].metrics["current_counter"] == 0
    assert result.incidents[0].priority == "low"
    assert not any(t.endswith("_loss") for t in _types(result))


# TC-DET-06B reset + within-batch loss -> both fire
def test_tc_det_06b_reset_plus_loss():
    scenario, _ = SCENARIOS["counter_reset"]
    scenario = scenario.model_copy(update={"loss_patterns": {"collector": 0.10}})
    batch = generate_batch(scenario)
    result = detect(batch, PIPELINE_ID)
    assert "counter_reset" in _types(result)
    assert "collection_loss" in _types(result)


# TC-DET-06C post-reset follow-up: no spurious reset
def test_tc_det_06c_post_reset_silent():
    scenario, _ = SCENARIOS["counter_reset"]
    scenario = scenario.model_copy(update={"counter_reset": False})
    batch = generate_batch(scenario)
    result = detect(batch, PIPELINE_ID)
    assert result.incidents == []


# TC-DET-07 S7 out-of-order
def test_tc_det_07_out_of_order():
    result = _run("out_of_order")
    assert _types(result) == ["out_of_order"]
    assert result.evidence[0].metrics["out_of_order_count"] >= 1
    assert result.incidents[0].priority == "low"


# TC-DET-08 S8 multi-stage loss
def test_tc_det_08_multi_stage_loss():
    result = _run("multi_stage_loss")
    ev = _by_type(result, "multi_stage_loss")[0]
    assert ev.type == "multi_stage_loss"
    assert len(ev.metrics["detected_stages"]) == 2
    assert result.incidents[0].priority == "critical"


# TC-DET-09 S9 processing loss 6%
def test_tc_det_09_processing_loss():
    result = _run("processing_loss")
    assert _types(result) == ["processing_loss"]
    assert result.evidence[0].metrics["unexplained_count"] == 60
    assert result.incidents[0].priority == "high"


# TC-DET-09B boundary: exactly 50/1000 silent (strict >)
def test_tc_det_09b_boundary_silent():
    result = _run("processing_loss_boundary")
    assert result.incidents == []


# TC-DET-10 S10 transmission loss 6%
def test_tc_det_10_transmission_loss():
    result = _run("transmission_loss")
    assert _types(result) == ["transmission_loss"]
    assert result.evidence[0].metrics["unexplained_count"] == 60
    assert result.incidents[0].priority == "high"


# TC-DET-10B boundary silent
def test_tc_det_10b_boundary_silent():
    result = _run("transmission_loss_boundary")
    assert result.incidents == []


# TC-DET-LV1 low-volume absolute path fires at 6
def test_tc_det_lv1_absolute_fires():
    result = _run("low_volume_loss")
    assert _types(result) == ["collection_loss"]
    assert result.evidence[0].metrics["threshold_applied"] == "absolute"
    assert result.incidents[0].priority == "medium"


# TC-DET-LV2 exactly 5 missing silent
def test_tc_det_lv2_absolute_silent():
    result = _run("low_volume_silent")
    assert result.incidents == []


# TC-DET-P1 pending never loss
def test_tc_det_p1_pending_no_loss():
    result = _run("pending_inflight")
    assert not any(t.endswith("_loss") for t in _types(result))


# TC-DET-THRESH delay threshold override
def test_tc_det_thresh_delay_override():
    result = _run("processing_delay", DetectionThresholds(delay_threshold_ms=400))
    assert result.incidents == []


# TC-DET-THRESH2 loss threshold override
def test_tc_det_thresh2_loss_override():
    result = _run("collector_loss", DetectionThresholds(loss_threshold_pct=0.20))
    assert result.incidents == []
