"""AI explainer tests (Person 3) — blueprint §5, matrix §4.2 row 8 / A22.

Covers the deterministic fallback (with/without evidence), live-AI success,
malformed output, provider failure, timeout, missing key, prompt
sanitization, the 5 prompts/min limiter, the strict output model, and the
endpoint integration (keyless -> 200 + confidence 0.5, mirroring CP-3
`test_tc_api_11`).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.logguard.api.dependencies import ai_rate_limiter, rate_limiter
from app.logguard.config import get_settings
from app.logguard.intelligence import ai_explainer
from app.logguard.intelligence.ai_explainer import (
    AIExplanationOutput,
    build_explainer_input,
    build_prompt,
    explain_incident,
    fallback_explanation,
)

EVIDENCE = [
    {
        "type": "collection_loss",
        "metrics": {
            "stage": "collector",
            "expected": 1000,
            "actual": 900,
            "loss_count": 100,
            "loss_pct": 0.10,
            "unexplained_count": 100,
            "threshold_applied": "percentage",
        },
        "description": "100 of 1000 expected events missing at collector (10.0%)",
    }
]
PIPELINE = {
    "name": "Example Pipeline",
    "stages": ["collector", "transmitter", "processor", "storage"],
}


@pytest.fixture(autouse=True)
def _reset_state():
    ai_rate_limiter.reset()
    rate_limiter.reset()
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _enable_groq(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_dummy")
    get_settings.cache_clear()


# --- deterministic fallback -------------------------------------------------

def test_fallback_with_evidence_uses_first_description():
    result = explain_incident(incident_id=uuid.uuid4(), evidence=EVIDENCE, pipeline=PIPELINE)
    assert result.source == "fallback"
    assert result.confidence == 0.5
    assert result.body == EVIDENCE[0]["description"]
    assert result.references == []


def test_fallback_no_evidence_generic_message():
    result = explain_incident(incident_id=uuid.uuid4(), evidence=[], pipeline=PIPELINE)
    assert result.source == "fallback"
    assert result.confidence == 0.5
    assert result.body == "No anomalies detected."


def test_fallback_accepts_orm_rows():
    from app.logguard.models.detection import DetectionEvidence

    model_ev = [
        DetectionEvidence(
            id=uuid.uuid4(),
            incident_id=uuid.uuid4(),
            type="transmission_loss",
            description="90 of 900 expected events missing at transmitter (10.0%)",
            metrics={"stage": "transmitter"},
            timestamp=datetime.now(),
        )
    ]
    result = fallback_explanation(model_ev)
    assert result.confidence == 0.5
    assert result.body.startswith("90 of 900")


def test_missing_key_never_calls_groq(monkeypatch):
    called = {"n": 0}

    def fake(prompt, *, api_key, model, timeout):
        called["n"] += 1
        return "{}"

    monkeypatch.setattr(ai_explainer, "_call_groq", fake)
    result = explain_incident(incident_id=uuid.uuid4(), evidence=EVIDENCE, pipeline=PIPELINE)
    assert result.source == "fallback"
    assert called["n"] == 0


# --- live AI path (stubbed) -------------------------------------------------

def test_ai_success_returns_structured_output(monkeypatch):
    _enable_groq(monkeypatch)

    def fake(prompt, *, api_key, model, timeout):
        assert "EVIDENCE" in prompt
        return json.dumps(
            {
                "title": "Backpressure at collector",
                "body": "100 of 1000 events missing at collector.",
                "confidence": 0.82,
                "references": ["https://docs.vector.dev/guide/backpressure"],
            }
        )

    monkeypatch.setattr(ai_explainer, "_call_groq", fake)
    result = explain_incident(incident_id=uuid.uuid4(), evidence=EVIDENCE, pipeline=PIPELINE)
    assert result.source == "ai"
    assert result.confidence == 0.82
    assert result.title == "Backpressure at collector"
    assert result.references == ["https://docs.vector.dev/guide/backpressure"]


def test_ai_malformed_output_falls_back(monkeypatch):
    _enable_groq(monkeypatch)
    monkeypatch.setattr(ai_explainer, "_call_groq", lambda *a, **k: "this is not json")
    result = explain_incident(incident_id=uuid.uuid4(), evidence=EVIDENCE, pipeline=PIPELINE)
    assert result.source == "fallback"
    assert result.confidence == 0.5


def test_ai_api_failure_falls_back(monkeypatch):
    _enable_groq(monkeypatch)

    def boom(prompt, *, api_key, model, timeout):
        raise RuntimeError("provider 500")

    monkeypatch.setattr(ai_explainer, "_call_groq", boom)
    result = explain_incident(incident_id=uuid.uuid4(), evidence=EVIDENCE, pipeline=PIPELINE)
    assert result.source == "fallback"
    assert result.confidence == 0.5
    assert result.body == EVIDENCE[0]["description"]


def test_ai_timeout_falls_back(monkeypatch):
    _enable_groq(monkeypatch)

    def slow(prompt, *, api_key, model, timeout):
        raise TimeoutError("groq timeout")

    monkeypatch.setattr(ai_explainer, "_call_groq", slow)
    result = explain_incident(incident_id=uuid.uuid4(), evidence=EVIDENCE, pipeline=PIPELINE)
    assert result.source == "fallback"


def test_ai_rate_limit_falls_back_after_five(monkeypatch):
    _enable_groq(monkeypatch)
    monkeypatch.setattr(
        ai_explainer,
        "_call_groq",
        lambda *a, **k: json.dumps({"title": "t", "body": "b", "confidence": 0.7}),
    )
    sources = [
        explain_incident(
            incident_id=uuid.uuid4(),
            evidence=EVIDENCE,
            pipeline=PIPELINE,
            client_ip="1.2.3.4",
        ).source
        for _ in range(6)
    ]
    assert sources[:5] == ["ai"] * 5
    assert sources[5] == "fallback"


# --- prompt hygiene + output contract --------------------------------------

def test_prompt_uses_structured_payload_not_raw_text():
    payload = build_explainer_input("incident-1", EVIDENCE, PIPELINE)
    prompt = build_prompt(payload)
    assert payload["incident_id"] == "incident-1"
    assert payload["evidence"][0]["type"] == "collection_loss"
    assert payload["pipeline"]["stages"] == PIPELINE["stages"]
    embedded = json.loads(prompt.split("EVIDENCE:\n", 1)[1])
    assert embedded["incident_id"] == "incident-1"


def test_ai_output_model_bounds():
    with pytest.raises(Exception):
        AIExplanationOutput(title="", body="b", confidence=0.5)
    with pytest.raises(Exception):
        AIExplanationOutput(title="t", body="b", confidence=1.5)
    assert AIExplanationOutput(title="t", body="b", confidence=1.0).confidence == 1.0
    assert AIExplanationOutput(title="t", body="b", confidence=0.0).references == []


# --- endpoint integration (keyless -> deterministic 0.5) -------------------

def test_explain_endpoint_keyless_returns_200_confidence_05(tmp_path, monkeypatch):
    from app.logguard.main import create_app
    from app.logguard.storage.database import init_db, make_engine, make_session_factory, session_scope
    from app.logguard.storage.models import DetectionEvidenceRow, IncidentRow, utcnow
    from app.logguard.storage.repository import StorageRepository

    api_key = "11111111-2222-4333-8444-555555555555"
    monkeypatch.setenv("API_AUTH_KEY", api_key)
    get_settings.cache_clear()

    engine = make_engine(f"sqlite:///{tmp_path / 'explain.db'}")
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        pid = StorageRepository(session).ensure_default_pipeline().id

    with session_scope(factory) as s:
        incident = IncidentRow(
            id=uuid.uuid4().hex,
            pipeline_id=pid,
            batch_id=uuid.uuid4().hex,
            detected_at=utcnow(),
            status="open",
            priority="high",
            created_by="system:detection-engine",
        )
        s.add(incident)
        s.flush()
        s.add(
            DetectionEvidenceRow(
                id=uuid.uuid4().hex,
                incident_id=incident.id,
                type="collection_loss",
                description="100 of 1000 expected events missing at collector (10.0%)",
                metrics={"stage": "collector", "expected": 1000, "actual": 900},
                timestamp=utcnow(),
            )
        )
    incident_id_dashed = str(uuid.UUID(incident.id))

    app = create_app()
    app.state.engine = engine
    app.state.session_factory = factory
    with TestClient(app, raise_server_exceptions=False) as c:
        resp = c.post(
            f"/api/v1/incidents/{incident_id_dashed}/explain",
            json={},
            headers={"X-API-KEY": api_key},
        )
        assert resp.status_code == 200
        assert resp.json()["confidence"] == 0.5
