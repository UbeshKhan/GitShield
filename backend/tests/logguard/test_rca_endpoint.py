"""CP-16 API-level tests: GET /api/v1/incidents/{id}/root-cause.

Covers the live endpoint through the real FastAPI app (TestClient): every
evidence category, the CP-15 insufficient-evidence path, the deterministic
fallback when Groq fails, the optional Adaptation AI provider path, 404 for
unknown incidents, and regression of the frozen CP-4 explain contract.
"""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.logguard.api.dependencies import rate_limiter
from app.logguard.config import Settings, get_settings
from app.logguard.intelligence import adaptation_ai
from app.logguard.main import create_app
from app.logguard.storage.database import init_db, make_engine, make_session_factory, session_scope
from app.logguard.storage.models import DetectionEvidenceRow, IncidentRow, utcnow
from app.logguard.storage.repository import StorageRepository

TEST_KEY = "11111111-2222-4333-8444-555555555555"
DEFAULT_PIPELINE_ID = "550e8400-e29b-41d4-a716-446655440010"
UNKNOWN_UUID = "550e8400-e29b-41d4-a716-446655440999"
UUID_HEX_DEFAULT = uuid.UUID(DEFAULT_PIPELINE_ID).hex


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("API_AUTH_KEY", TEST_KEY)
    get_settings.cache_clear()
    rate_limiter.reset()

    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        StorageRepository(session).ensure_default_pipeline()

    app = create_app()
    app.state.engine = engine
    app.state.session_factory = factory
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def _seed_incident(client, ev_type: str, ev_metrics: dict, priority: str = "high") -> str:
    """Seed one incident with a single evidence row; return the dashed UUID."""
    engine = client.app.state.engine
    factory = client.app.state.session_factory
    with session_scope(factory) as session:
        incident = IncidentRow(
            id=uuid.uuid4().hex,
            pipeline_id=UUID_HEX_DEFAULT,
            batch_id=uuid.uuid4().hex,
            detected_at=utcnow(),
            status="open",
            priority=priority,
            created_by="test:rca-endpoint",
        )
        session.add(incident)
        session.flush()
        session.add(
            DetectionEvidenceRow(
                id=uuid.uuid4().hex,
                incident_id=incident.id,
                type=ev_type,
                description=f"{ev_type} observed",
                metrics=ev_metrics,
                timestamp=utcnow(),
            )
        )
        return str(uuid.UUID(incident.id))


# --------------------------------------------------------------------- #
# Category mapping
# --------------------------------------------------------------------- #
def test_root_cause_source_silence(client):
    iid = _seed_incident(client, "source_silence", {"stage": "collector", "source": "app-1"})
    r = client.get(f"/api/v1/incidents/{iid}/root-cause")
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["category"] == "application_silence"
    assert b["confidence"] == "confirmed"
    assert b["source"] == "fallback"  # no Groq key configured
    assert "collector" in b["affected_stages"]
    assert len(b["timeline"]) >= 2
    assert b["recommended_actions"]
    assert b["evidence_summary"] == {"source_silence": 1}
    assert b["title"]
    assert b["body"]


def test_root_cause_multi_stage_loss(client):
    iid = _seed_incident(
        client, "multi_stage_loss", {"stages": ["collector", "transmitter"], "expected": 100, "actual": 20}
    )
    b = client.get(f"/api/v1/incidents/{iid}/root-cause").json()
    assert b["category"] == "data_loss"
    assert b["confidence"] == "confirmed"
    assert set(b["affected_stages"]) == {"collector", "transmitter"}


def test_root_cause_volume_drop(client):
    iid = _seed_incident(client, "volume_drop", {"stage": "transmitter", "drop_percent": 80})
    b = client.get(f"/api/v1/incidents/{iid}/root-cause").json()
    assert b["category"] == "pipeline_congestion"
    assert b["confidence"] == "likely"
    assert "transmitter" in b["affected_stages"]


def test_root_cause_transmission_loss(client):
    iid = _seed_incident(client, "transmission_loss", {"stage": "transmitter"})
    b = client.get(f"/api/v1/incidents/{iid}/root-cause").json()
    assert b["category"] == "ingestion_failure"
    assert b["confidence"] == "confirmed"


def test_root_cause_processing_loss(client):
    iid = _seed_incident(client, "processing_delay", {"stage": "processor"})
    b = client.get(f"/api/v1/incidents/{iid}/root-cause").json()
    assert b["category"] == "processing_loss"
    assert b["confidence"] == "likely"


# --------------------------------------------------------------------- #
# CP-15 insufficient-evidence handling
# --------------------------------------------------------------------- #
def test_root_cause_insufficient_state(client):
    """CP-15 marks a window insufficient -> category must be
    `insufficient_evidence` with its own (non-guessing) recommendations."""
    iid = _seed_incident(
        client, "out_of_order", {"stage": "processor", "state": "insufficient"}
    )
    b = client.get(f"/api/v1/incidents/{iid}/root-cause").json()
    assert b["category"] == "insufficient_evidence"
    assert b["confidence"] == "unknown"
    assert b["recommended_actions"][0].startswith("No concrete root cause")
    assert b["evidence_summary"] == {"out_of_order": 1}


def test_root_cause_no_state_falls_to_unknown(client):
    """Evidence without a CP-15 state is not an 'insufficient' claim —
    it stays `unknown`."""
    iid = _seed_incident(client, "out_of_order", {"stage": "processor"})
    b = client.get(f"/api/v1/incidents/{iid}/root-cause").json()
    assert b["category"] == "unknown"
    assert b["confidence"] == "unknown"


# --------------------------------------------------------------------- #
# 404
# --------------------------------------------------------------------- #
def test_root_cause_unknown_incident_404(client):
    r = client.get(f"/api/v1/incidents/{UNKNOWN_UUID}/root-cause")
    assert r.status_code == 404
    assert r.json()["detail"]


# --------------------------------------------------------------------- #
# Groq failure -> deterministic fallback (never 500)
# --------------------------------------------------------------------- #
def test_root_cause_groq_failure_falls_back(client, monkeypatch):
    """With a key configured but Groq raising, the endpoint must still
    return 200 with the deterministic fallback (source=fallback)."""
    import app.logguard.intelligence.ai_explainer as ai_explainer

    class _FakeSettings(Settings):
        groq_api_key: str = "fake-key-for-testing"

    fake_settings = _FakeSettings()

    def _raise(prompt, **kwargs):
        raise RuntimeError("groq outage (simulated)")

    monkeypatch.setattr(ai_explainer, "get_settings", lambda: fake_settings)
    monkeypatch.setattr(ai_explainer, "_call_groq", _raise)

    iid = _seed_incident(client, "source_silence", {"stage": "collector"})
    r = client.get(f"/api/v1/incidents/{iid}/root-cause")
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["source"] == "fallback"
    assert b["title"] == "Possible pipeline disruption"
    assert b["category"] == "application_silence"


# --------------------------------------------------------------------- #
# Adaptation AI provider path
# --------------------------------------------------------------------- #
class _FakeAdaptationProvider(adaptation_ai.AdaptationAIProvider):
    def analyze(
        self,
        incident_id,
        pipeline_id,
        batch_id,
        detected_at,
        status,
        priority,
        evidence,
        pipeline_name,
        pipeline_stages,
    ) -> dict:
        return {
            "category": "storage_issue",
            "confidence": "likely",
            "title": "Adaptation AI: storage pressure",
            "body": "Adaptation AI correlated telemetry and points at storage.",
        }


def test_root_cause_adaptation_ai_provider(client):
    provider = _FakeAdaptationProvider()
    adaptation_ai.set_active_provider(provider)
    try:
        iid = _seed_incident(client, "source_silence", {"stage": "collector"})
        b = client.get(f"/api/v1/incidents/{iid}/root-cause").json()
        assert b["source"] == "adaptation_ai"
        assert b["category"] == "storage_issue"
        assert b["title"] == "Adaptation AI: storage pressure"
        # setdefaults applied by try_adaptation_ai
        assert b["timeline"] is not None
        assert b["recommended_actions"] is not None
    finally:
        adaptation_ai.set_active_provider(None)


def test_root_cause_no_provider_uses_fallback(client):
    assert adaptation_ai.get_active_provider() is None
    iid = _seed_incident(client, "source_silence", {"stage": "collector"})
    b = client.get(f"/api/v1/incidents/{iid}/root-cause").json()
    assert b["source"] == "fallback"


# --------------------------------------------------------------------- #
# Regression: frozen CP-4 explain contract still intact
# --------------------------------------------------------------------- #
def test_explain_endpoint_regression(client):
    iid = _seed_incident(client, "source_silence", {"stage": "collector"})
    headers = {"X-API-KEY": TEST_KEY}
    first = client.post(f"/api/v1/incidents/{iid}/explain", json={}, headers=headers)
    assert first.status_code == 200
    assert first.json()["confidence"] == 0.5
    second = client.post(f"/api/v1/incidents/{iid}/explain", json={}, headers=headers)
    assert second.status_code == 409
