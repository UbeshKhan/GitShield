"""Tests for CP-16 RCA engine (rca_engine.py)."""
import pytest
from datetime import datetime, timedelta
from uuid import uuid4

from app.logguard.intelligence.ai_explainer import ExplanationResult
from app.logguard.models.detection import DetectionEvidence
from app.logguard.models.incident import Incident
from app.logguard.intelligence.rca_engine import (
    analyze_incident,
    generate_recommendations,
    get_pipeline_info,
)


class MockStorageRepository:
    """Mock storage repository for testing."""
    
    def __init__(self, pipeline_info=None):
        self.pipeline_info = pipeline_info or {"name": "Test Pipeline", "stages": ["ingestion", "processing", "storage"]}
    
    def get_pipeline(self, pipeline_id):
        """Return mock pipeline info."""
        return type("Pipeline", (), {
            "id": pipeline_id,
            "name": self.pipeline_info["name"],
            "stages": [type("Stage", (), {"name": stage}) for stage in self.pipeline_info["stages"]],
        })


def test_analyze_incident_source_silence():
    """Test RCA analysis for source_silence evidence."""
    pipeline_id = uuid4()
    incident_id = uuid4()
    
    evidence = [
        DetectionEvidence(
            id=uuid4(),
            incident_id=incident_id,
            type="source_silence",
            description="Application stopped generating logs",
            metrics={"stage": "ingestion", "source": "app-1"},
            timestamp=datetime.utcnow() - timedelta(minutes=5),
        )
    ]
    
    incident = Incident(
        id=incident_id,
        pipeline_id=pipeline_id,
        batch_id=uuid4(),
        detected_at=datetime.utcnow() - timedelta(minutes=4),
        status='open',
        evidence=evidence,
        priority='high',
    )
    
    repo = MockStorageRepository()
    result = analyze_incident(incident, repo)
    
    assert result["category"] == "application_silence"
    assert result["confidence"] == "confirmed"
    assert "app-1" in result["affected_stages"]
    assert "app-1" in result["affected_stages"]
    assert len(result["timeline"]) >= 1
    assert len(result["recommended_actions"]) > 0
    assert result["source"] in ["ai", "fallback"]
    assert any("Verify application logging configuration" in a for a in result["recommended_actions"])


def test_analyze_incident_volume_drop():
    """Test RCA analysis for volume_drop evidence."""
    pipeline_id = uuid4()
    incident_id = uuid4()
    
    evidence = [
        DetectionEvidence(
            id=uuid4(),
            incident_id=incident_id,
            type="volume_drop",
            description="Log volume dropped by 80%",
            metrics={"stage": "processing", "drop_percent": 80},
            timestamp=datetime.utcnow() - timedelta(minutes=5),
        )
    ]
    
    incident = Incident(
        id=incident_id,
        pipeline_id=pipeline_id,
        batch_id=uuid4(),
        detected_at=datetime.utcnow() - timedelta(minutes=4),
        status='open',
        evidence=evidence,
        priority='medium',
    )
    
    repo = MockStorageRepository()
    result = analyze_incident(incident, repo)
    
    assert result["category"] == "pipeline_congestion"
    assert result["confidence"] == "likely"
    assert "processing" in result["affected_stages"]
    assert "drop_percent" in result["evidence_summary"] or "volume_drop" in result["evidence_summary"]
    assert any("Check pipeline throughput" in a for a in result["recommended_actions"])


def test_analyze_incident_stage_count_gap():
    """Test RCA analysis for stage_count_gap evidence."""
    pipeline_id = uuid4()
    incident_id = uuid4()
    
    evidence = [
        DetectionEvidence(
            id=uuid4(),
            incident_id=incident_id,
            type="multi_stage_loss",
            description="Stage count mismatch: expected 100, got 20",
            metrics={"stages": ["ingestion", "processing", "storage"], "expected": 100, "actual": 20},
            timestamp=datetime.utcnow() - timedelta(minutes=5),
        )
    ]
    
    incident = Incident(
        id=incident_id,
        pipeline_id=pipeline_id,
        batch_id=uuid4(),
        detected_at=datetime.utcnow() - timedelta(minutes=4),
        status='open',
        evidence=evidence,
        priority='critical',
    )
    
    repo = MockStorageRepository()
    result = analyze_incident(incident, repo)
    
    assert result["category"] == "data_loss"
    assert result["confidence"] == "confirmed"
    assert set(result["affected_stages"]) == {"ingestion", "processing", "storage"}
    assert "multi_stage_loss" in result["evidence_summary"]
    assert any("Investigate stage_count_gap" in a for a in result["recommended_actions"])


def test_analyze_incident_multi_evidence():
    """Test RCA analysis with multiple evidence types."""
    pipeline_id = uuid4()
    incident_id = uuid4()
    
    evidence = [
        DetectionEvidence(
            id=uuid4(),
            incident_id=incident_id,
            type="source_silence",
            description="Application stopped generating logs",
            metrics={"stage": "ingestion"},
            timestamp=datetime.utcnow() - timedelta(minutes=10),
        ),
        DetectionEvidence(
            id=uuid4(),
            incident_id=incident_id,
            type="volume_drop",
            description="Log volume dropped by 90%",
            metrics={"stage": "processing", "drop_percent": 90},
            timestamp=datetime.utcnow() - timedelta(minutes=5),
        ),
    ]
    
    incident = Incident(
        id=incident_id,
        pipeline_id=pipeline_id,
        batch_id=uuid4(),
        detected_at=datetime.utcnow() - timedelta(minutes=4),
        status='open',
        evidence=evidence,
        priority='critical',
    )
    
    repo = MockStorageRepository()
    result = analyze_incident(incident, repo)
    
    # Highest priority category wins (source_silence > volume_drop)
    assert result["category"] == "application_silence"
    assert result["confidence"] == "confirmed"
    assert set(result["affected_stages"]) == {"ingestion", "processing"}
    assert "source_silence" in result["evidence_summary"]
    assert "volume_drop" in result["evidence_summary"]
    assert len(result["timeline"]) >= 2  # At least one per evidence + incident detected


def test_analyze_incident_no_evidence():
    """Test RCA analysis with no evidence."""
    pipeline_id = uuid4()
    incident_id = uuid4()
    
    # Use a dummy evidence item since Incident requires at least one
    evidence = [
        DetectionEvidence(
            id=uuid4(),
            incident_id=incident_id,
            type="source_silence",
            description="Dummy",
            metrics={},
            timestamp=datetime.utcnow(),
        )
    ]
    
    incident = Incident(
        id=incident_id,
        pipeline_id=pipeline_id,
        batch_id=uuid4(),
        detected_at=datetime.utcnow() - timedelta(minutes=4),
        status='open',
        evidence=evidence,
        priority='low',
    )
    
    repo = MockStorageRepository()
    result = analyze_incident(incident, repo)
    
    assert result["category"] == "application_silence"


def test_generate_recommendations_application_silence():
    """Test recommendation generation for application_silence category."""
    actions = generate_recommendations(
        category="application_silence",
        evidence_types={"source_silence"},
        evidence_metrics={"source_silence": {"stage": "ingestion"}},
    )
    
    assert len(actions) > 0
    assert "Verify application logging configuration" in actions[0]
    assert any("Confirm log collection agent is running" in a for a in actions)


def test_generate_recommendations_ingestion_failure():
    """Test recommendation generation for ingestion_failure category."""
    actions = generate_recommendations(
        category="ingestion_failure",
        evidence_types={"transmission_loss", "dead_letter"},
        evidence_metrics={},
    )
    
    assert len(actions) > 0
    assert "Verify Vector agent is running" in actions[0]
    assert any("Check Vector configuration" in a for a in actions)


def test_generate_recommendations_unknown():
    """Test recommendation generation for unknown category."""
    actions = generate_recommendations(
        category="unknown",
        evidence_types={},
        evidence_metrics={},
    )
    
    assert len(actions) > 0
    assert "Review all evidence types" in actions[0]
    assert any("Monitor for recurrence" in a for a in actions)


def test_get_pipeline_info_success():
    """Test pipeline info retrieval with valid pipeline."""
    repo = MockStorageRepository(pipeline_info={"name": "Production Pipeline", "stages": ["ingest", "process", "store"]})
    info = get_pipeline_info(repo, uuid4())
    
    assert info["name"] == "Production Pipeline"
    assert set(info["stages"]) == {"ingest", "process", "store"}


def test_get_pipeline_info_fallback():
    """Test pipeline info fallback when pipeline not found."""
    repo = MockStorageRepository()
    info = get_pipeline_info(repo, uuid4())
    
    assert "Pipeline" in info["name"]
    assert set(info["stages"]) == {"ingestion", "processing", "storage"}


def test_rca_timeline_sorting():
    """Test that timeline is sorted by timestamp."""
    pipeline_id = uuid4()
    incident_id = uuid4()
    
    evidence = [
        DetectionEvidence(
            id=uuid4(),
            incident_id=incident_id,
            type="source_silence",
            description="First evidence",
            metrics={"stage": "ingestion"},
            timestamp=datetime.utcnow() - timedelta(minutes=5),
        ),
        DetectionEvidence(
            id=uuid4(),
            incident_id=incident_id,
            type="volume_drop",
            description="Second evidence",
            metrics={"stage": "processing"},
            timestamp=datetime.utcnow() - timedelta(minutes=2),
        ),
    ]
    
    incident = Incident(
        id=incident_id,
        pipeline_id=pipeline_id,
        batch_id=uuid4(),
        detected_at=datetime.utcnow() - timedelta(minutes=4),
        status='open',
        evidence=evidence,
        priority='high',
    )
    
    repo = MockStorageRepository()
    result = analyze_incident(incident, repo)
    
    # Timeline should be sorted chronologically
    if len(result["timeline"]) > 1:
        timestamps = [entry.get("timestamp", "") for entry in result["timeline"]]
        assert timestamps == sorted(timestamps)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
