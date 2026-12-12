"""Model validation tests — domain scope (Person 2): pipeline, evidence, incident.

Covers matrix §5.1 TC-MODEL cases 04, 05, 10, 11, 12.
"""
import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.logguard.models.detection import DetectionEvidence
from app.logguard.models.incident import Incident, RootCauseExplanation
from app.logguard.models.pipeline import Pipeline, PipelineStage


def _uuid() -> "uuid.UUID":
    return uuid.uuid4()


def _dt() -> datetime:
    return datetime(2026, 12, 11, 18, 0, 0, 0, tzinfo=timezone.utc)


def _evidence() -> DetectionEvidence:
    return DetectionEvidence(
        id=_uuid(),
        incident_id=_uuid(),
        type="collection_loss",
        description="100 of 1000 missing at collector",
        metrics={"stage": "collector", "expected": 1000, "actual": 900},
        timestamp=_dt(),
    )


def test_tc_model_04_confidence_out_of_range():
    for bad in (1.2, -0.1):
        with pytest.raises(ValidationError):
            RootCauseExplanation(
                id=_uuid(),
                incident_id=_uuid(),
                title="t",
                body="b",
                confidence=bad,
                evidence_ids=[_uuid()],
                created_at=_dt(),
            )


def test_tc_model_05_confidence_inclusive_bounds():
    for ok in (0.0, 1.0):
        exp = RootCauseExplanation(
            id=_uuid(),
            incident_id=_uuid(),
            title="t",
            body="b",
            confidence=ok,
            evidence_ids=[_uuid()],
            created_at=_dt(),
        )
        assert exp.confidence == ok


def test_tc_model_10_incident_invalid_priority():
    with pytest.raises(ValidationError):
        Incident(
            id=_uuid(),
            pipeline_id=_uuid(),
            batch_id=_uuid(),
            detected_at=_dt(),
            status="open",
            evidence=[_evidence()],
            priority="urgent",
        )


def test_tc_model_11_evidence_invalid_type():
    with pytest.raises(ValidationError):
        DetectionEvidence(
            id=_uuid(),
            incident_id=_uuid(),
            type="slow",
            description="d",
            metrics={},
            timestamp=_dt(),
        )


def test_tc_model_12_pipeline_duplicate_stage_names():
    with pytest.raises(ValidationError):
        Pipeline(
            id=_uuid(),
            name="p",
            stages=[PipelineStage(name="collector"), PipelineStage(name="collector")],
            created_at=_dt(),
            updated_at=_dt(),
        )
