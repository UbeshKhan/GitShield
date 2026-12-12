"""API contract tests (Person 3): matrix TC-API-01...19 (CP-2 subset).

Covers the Milestone 1 acceptance criteria: auth 401/403 (TC-API-01/02),
batch ingest + duplicate 409 (TC-API-03/04), invalid status 400 (TC-API-05),
simulation validation + 202 (TC-API-06/07), pipeline 404/400 (TC-API-08/09),
incident 404 (TC-API-10), explain 404/409/force (TC-API-11/12/13),
collectors empty (TC-API-14), rate limit 429 (TC-API-15), dashboard
(TC-API-16), generic 500 (TC-API-17), health unknown->healthy (TC-API-18/19).
"""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.logguard.api.dependencies import rate_limiter
from app.logguard.config import get_settings
from app.logguard.main import create_app
from app.logguard.storage.database import init_db, make_engine, make_session_factory, session_scope
from app.logguard.storage.models import IncidentRow, utcnow
from app.logguard.storage.repository import StorageRepository

TEST_KEY = "11111111-2222-4333-8444-555555555555"
DEFAULT_PIPELINE_ID = "550e8400-e29b-41d4-a716-446655440010"
UNKNOWN_UUID = "550e8400-e29b-41d4-a716-446655440999"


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


def _event(stage="collector", status="processed", ts="2026-12-11T18:00:00.000Z"):
    return {
        "event_id": str(uuid.uuid4()),
        "stage": stage,
        "timestamp": ts,
        "payload": {"level": "INFO", "message": "ok"},
        "status": status,
        "error": None,
    }


def _batch(events=None, batch_id=None):
    return {
        "batch_id": batch_id or str(uuid.uuid4()),
        "ingestion_time": "2026-12-11T18:00:00.000Z",
        "source": "simulator",
        "source_id": "test-001",
        "events": events if events is not None else [_event()],
    }


def _seed_incident(client):
    engine = client.app.state.engine
    factory = client.app.state.session_factory
    with session_scope(factory) as session:
        from app.logguard.storage.models import DetectionEvidenceRow

        incident = IncidentRow(
            id=uuid.uuid4().hex,
            pipeline_id=UUID_HEX_DEFAULT,
            batch_id=uuid.uuid4().hex,
            detected_at=utcnow(),
            status="open",
            priority="high",
            created_by="system:detection-engine",
        )
        session.add(incident)
        session.flush()
        session.add(
            DetectionEvidenceRow(
                id=uuid.uuid4().hex,
                incident_id=incident.id,
                type="collection_loss",
                description="100 of 1000 expected events missing at collector (10.0%)",
                metrics={"stage": "collector", "expected": 1000, "actual": 900},
                timestamp=utcnow(),
            )
        )
        return incident.id


UUID_HEX_DEFAULT = uuid.UUID(DEFAULT_PIPELINE_ID).hex


# --- health router (kickoff gate) -----------------------------------------

def test_health_endpoint_200(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


# --- TC-API-01/02 auth ------------------------------------------------------

def test_tc_api_01_missing_key_401(client):
    resp = client.post("/api/v1/telemetry/batches", json=_batch())
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Missing X-API-KEY header"
    assert resp.json()["status"] == 401


def test_tc_api_02_wrong_key_403(client):
    resp = client.post(
        "/api/v1/telemetry/batches", json=_batch(), headers={"X-API-KEY": "wrong"}
    )
    assert resp.status_code == 403


# --- TC-API-03/04/05 telemetry ingest --------------------------------------

def test_tc_api_03_valid_batch_201(client):
    resp = client.post(
        "/api/v1/telemetry/batches", json=_batch(), headers={"X-API-KEY": TEST_KEY}
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["count"] == 1
    assert body["batch_id"]


def test_tc_api_04_duplicate_batch_409(client):
    batch_id = str(uuid.uuid4())
    headers = {"X-API-KEY": TEST_KEY}
    first = client.post("/api/v1/telemetry/batches", json=_batch(batch_id=batch_id), headers=headers)
    assert first.status_code == 201
    second = client.post("/api/v1/telemetry/batches", json=_batch(batch_id=batch_id), headers=headers)
    assert second.status_code == 409


def test_tc_api_05_pending_status_400(client):
    batch = _batch(events=[_event(status="pending")])
    resp = client.post("/api/v1/telemetry/batches", json=batch, headers={"X-API-KEY": TEST_KEY})
    assert resp.status_code == 400
    assert "pending" not in resp.json()["detail"] or "Invalid" in resp.json()["detail"]


# --- TC-API-06/07 simulations ----------------------------------------------

def test_tc_api_06_unknown_loss_key_400(client):
    payload = {
        "scenario": {
            "name": "bad",
            "description": "bad scenario",
            "stages": ["collector", "transmitter"],
            "loss_patterns": {"queue": 0.1},
        }
    }
    resp = client.post("/api/v1/simulations/run", json=payload, headers={"X-API-KEY": TEST_KEY})
    assert resp.status_code == 400


def test_tc_api_07_valid_scenario_202(client):
    payload = {
        "scenario": {
            "name": "collector_loss",
            "description": "10% events lost at collector",
            "stages": ["collector", "transmitter", "processor", "storage"],
            "loss_patterns": {"collector": 0.1},
            "intentional_filter": False,
            "delay": 0,
            "duplicate_rate": 0,
            "out_of_order": False,
            "dead_letter_rate": None,
            "counter_reset": False,
        }
    }
    resp = client.post("/api/v1/simulations/run", json=payload, headers={"X-API-KEY": TEST_KEY})
    assert resp.status_code == 202
    assert resp.json()["status"] == "running"
    assert resp.json()["simulation_id"]


# --- TC-API-08/09 pipelines --------------------------------------------------

def test_tc_api_08_unknown_pipeline_404(client):
    resp = client.get(f"/api/v1/pipelines/{UNKNOWN_UUID}")
    assert resp.status_code == 404


def test_tc_api_09_malformed_pipeline_id_400(client):
    resp = client.get("/api/v1/pipelines/not-a-uuid")
    assert resp.status_code == 400


def test_list_pipelines_projects_stage_strings(client):
    resp = client.get("/api/v1/pipelines")
    assert resp.status_code == 200
    assert resp.json()[0]["stages"] == ["collector", "transmitter", "processor", "storage"]


# --- TC-API-18/19 pipeline health (A23) -------------------------------------

def test_tc_api_18_health_unknown_before_batch(client):
    resp = client.get(f"/api/v1/pipelines/{DEFAULT_PIPELINE_ID}/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "unknown"
    assert body["last_batch_time"] is None
    assert body["metrics"]["collector_events"] == 0


def test_tc_api_19_health_healthy_after_batch(client):
    client.post("/api/v1/telemetry/batches", json=_batch(), headers={"X-API-KEY": TEST_KEY})
    resp = client.get(f"/api/v1/pipelines/{DEFAULT_PIPELINE_ID}/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["last_batch_time"] is not None
    assert body["metrics"]["collector_events"] == 1


# --- TC-API-10/11/12/13 incidents + explain ---------------------------------

def test_tc_api_10_unknown_incident_404(client):
    resp = client.get(f"/api/v1/incidents/{UNKNOWN_UUID}")
    assert resp.status_code == 404


def test_tc_api_11_explain_twice_409(client):
    incident_id = _seed_incident(client)
    dashed = str(uuid.UUID(incident_id))
    headers = {"X-API-KEY": TEST_KEY}
    first = client.post(f"/api/v1/incidents/{dashed}/explain", json={}, headers=headers)
    assert first.status_code == 200
    assert first.json()["confidence"] == 0.5
    second = client.post(f"/api/v1/incidents/{dashed}/explain", json={}, headers=headers)
    assert second.status_code == 409


def test_tc_api_12_explain_force_regenerates(client):
    incident_id = _seed_incident(client)
    dashed = str(uuid.UUID(incident_id))
    headers = {"X-API-KEY": TEST_KEY}
    client.post(f"/api/v1/incidents/{dashed}/explain", json={}, headers=headers)
    forced = client.post(
        f"/api/v1/incidents/{dashed}/explain", json={"force": True}, headers=headers
    )
    assert forced.status_code == 200


def test_tc_api_13_explain_unknown_404(client):
    resp = client.post(
        f"/api/v1/incidents/{UNKNOWN_UUID}/explain", json={}, headers={"X-API-KEY": TEST_KEY}
    )
    assert resp.status_code == 404


# --- TC-API-14 collectors ----------------------------------------------------

def test_tc_api_14_collectors_empty_list(client):
    resp = client.get("/api/v1/collectors")
    assert resp.status_code == 200
    assert resp.json() == []


# --- TC-API-15 rate limit -----------------------------------------------------

def test_tc_api_15_rate_limit_429(client):
    headers = {"X-API-KEY": TEST_KEY}
    last = None
    for _ in range(61):
        last = client.post("/api/v1/telemetry/batches", json=_batch(), headers=headers)
    assert last.status_code == 429


# --- TC-API-16 dashboard ------------------------------------------------------

def test_tc_api_16_dashboard_summary(client):
    resp = client.get("/api/v1/dashboard/summary")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_incidents"] >= 0
    assert "T" in body["last_update"]


# --- TC-API-17 generic 500 -----------------------------------------------------

def test_tc_api_17_generic_500(client, monkeypatch):
    def boom():
        raise RuntimeError("secret internals")

    monkeypatch.setattr(StorageRepository, "list_pipelines", boom)
    resp = client.get("/api/v1/pipelines")
    assert resp.status_code == 500
    assert resp.json()["detail"] == "Internal server error"
    assert "secret" not in resp.text
