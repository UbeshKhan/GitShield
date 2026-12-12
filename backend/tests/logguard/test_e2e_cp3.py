"""End-to-end CP-3 tests (Person 3): simulator -> ingestion -> detection.

Verifies incidents are generated from persisted telemetry for Normal and
S1–S10 via `POST /api/v1/simulations/run`, and that direct telemetry
ingestion also triggers detection.
"""
from __future__ import annotations

import pytest
from app.logguard.api.dependencies import rate_limiter
from app.logguard.config import get_settings
from app.logguard.ingestion.scenarios import SCENARIOS
from app.logguard.main import create_app
from app.logguard.storage.database import init_db, make_engine, make_session_factory, session_scope
from app.logguard.storage.repository import StorageRepository
from fastapi.testclient import TestClient

TEST_KEY = "11111111-2222-4333-8444-555555555555"
HEADERS = {"X-API-KEY": TEST_KEY}

# scenario name -> (expected primary evidence type or None, expected priority or None)
E2E_EXPECTATIONS = {
    "normal_baseline": (None, None),
    "collector_loss": ("collection_loss", "critical"),
    "intentional_filtering": ("intentional_filtering", "medium"),
    "processing_delay": ("processing_delay", "medium"),
    "dead_letter_queue": ("dead_letter", "medium"),
    "duplicate_inflation": ("duplicate_inflation", "low"),
    "counter_reset": ("counter_reset", "low"),
    "out_of_order": ("out_of_order", "low"),
    "multi_stage_loss": ("multi_stage_loss", "critical"),
    "processing_loss": ("processing_loss", "high"),
    "transmission_loss": ("transmission_loss", "high"),
}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("API_AUTH_KEY", TEST_KEY)
    get_settings.cache_clear()
    rate_limiter.reset()

    engine = make_engine(f"sqlite:///{tmp_path / 'e2e.db'}")
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        StorageRepository(session).ensure_default_pipeline()

    app = create_app()
    app.state.engine = engine
    app.state.session_factory = factory
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def _run_scenario(client, name: str):
    scenario, _ = SCENARIOS[name]
    payload = {"scenario": scenario.model_dump(mode="json")}
    resp = client.post("/api/v1/simulations/run", json=payload, headers=HEADERS)
    assert resp.status_code == 202, resp.text
    return resp


@pytest.mark.parametrize("name", sorted(E2E_EXPECTATIONS.keys()))
def test_e2e_scenario_generates_expected_incident(client, name):
    expected_type, expected_priority = E2E_EXPECTATIONS[name]
    _run_scenario(client, name)

    incidents = client.get("/api/v1/incidents").json()
    if expected_type is None:
        assert incidents == []
        return

    assert len(incidents) >= 1
    detail = client.get(f"/api/v1/incidents/{incidents[0]['id']}").json()
    types = [e["type"] for e in detail["evidence"]]
    assert expected_type in types
    assert detail["priority"] == expected_priority


def test_e2e_telemetry_ingest_triggers_detection(client):
    scenario, _ = SCENARIOS["collector_loss"]
    from app.logguard.ingestion.simulator import generate_batch

    batch = generate_batch(scenario)
    resp = client.post(
        "/api/v1/telemetry/batches", json=batch.model_dump(mode="json"), headers=HEADERS
    )
    assert resp.status_code == 201
    incidents = client.get("/api/v1/incidents").json()
    # CP-16 integration: for one lossy batch exactly two independent detectors
    # create an incident. CP-14 needs cross-batch history and stays silent here.
    assert len(incidents) == 2
    assert [item["priority"] for item in incidents] == ["critical", "critical"]

    # Attribution and evidence type come from the stored rows (the frozen API
    # does not expose created_by), so the split is deterministic.
    from app.logguard.storage.models import IncidentRow

    with session_scope(client.app.state.session_factory) as session:
        rows = session.query(IncidentRow).all()
        owners = sorted(row.created_by for row in rows)
        evidence_types = {row.created_by: [ev.type for ev in row.evidence] for row in rows}

    assert owners == ["system:detection-engine", "system:pipeline-discrepancy"]
    assert "collection_loss" in evidence_types["system:detection-engine"]
    assert "collection_loss" in evidence_types["system:pipeline-discrepancy"]

    # The frozen response contracts are unchanged.
    detail = client.get(f"/api/v1/incidents/{incidents[0]['id']}").json()
    assert set(detail) >= {"id", "pipeline_id", "batch_id", "detected_at", "status", "priority"}
    assert set(detail["evidence"][0]) == {"id", "type", "description", "metrics", "timestamp"}
