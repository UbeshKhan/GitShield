"""CP-16 integration tests: CP-14 disappearance + CP-15 discrepancy in one app.

Every test goes through the real ingestion endpoint, so the frozen detection
engine, CP-14 and CP-15 all run in the same order as production.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app.logguard.api.dependencies import rate_limiter
from app.logguard.config import get_settings
from app.logguard.detection.pipeline_discrepancies import reset_trackers
from app.logguard.main import create_app
from app.logguard.storage.database import (
    init_db,
    make_engine,
    make_session_factory,
    session_scope,
)
from app.logguard.storage.models import IncidentRow
from app.logguard.storage.repository import StorageRepository
from fastapi.testclient import TestClient

TEST_KEY = "11111111-2222-4333-8444-555555555555"
HEADERS = {"X-API-KEY": TEST_KEY}
DEFAULT_PIPELINE_ID = "550e8400-e29b-41d4-a716-446655440010"

CLEAN_COUNTS = {
    "generated": 1000,
    "collected": 1000,
    "transmitted": 1000,
    "processed": 1000,
    "stored": 1000,
}
LOSSY_COUNTS = {
    "generated": 1000,
    "collected": 800,
    "transmitted": 800,
    "processed": 800,
    "stored": 800,
}

CP14 = "system:disappearance-detector"
CP15 = "system:pipeline-discrepancy"
ENGINE = "system:detection-engine"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("API_AUTH_KEY", TEST_KEY)
    get_settings.cache_clear()
    rate_limiter.reset()
    reset_trackers()

    engine = make_engine(f"sqlite:///{tmp_path / 'integration.db'}")
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        StorageRepository(session).ensure_default_pipeline()

    app = create_app()
    app.state.engine = engine
    app.state.session_factory = factory
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
    reset_trackers()


def _event(ts: str = "2026-12-12T10:00:00.000Z", stage: str = "collector") -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "stage": stage,
        "timestamp": ts,
        "payload": {"level": "INFO", "message": "ok"},
        "status": "processed",
        "error": None,
    }


def _post(client, ts: datetime, counts: dict, source_id: str = "app-1") -> dict:
    payload = {
        "batch_id": str(uuid.uuid4()),
        "ingestion_time": ts.isoformat().replace("+00:00", "Z"),
        "source": "collector-1",
        "source_id": source_id,
        "events": [_event(ts.isoformat().replace("+00:00", "Z"))],
        "metadata": {"stage_counts": counts},
    }
    response = client.post("/api/v1/telemetry/batches", json=payload, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def _incidents(client) -> list[dict]:
    factory = client.app.state.session_factory
    with session_scope(factory) as session:
        rows = session.query(IncidentRow).order_by(IncidentRow.detected_at).all()
        return [
            {
                "id": row.id,
                "batch_id": row.batch_id,
                "status": row.status,
                "priority": row.priority,
                "created_by": row.created_by,
                "evidence": [item.type for item in row.evidence],
                "metrics": [item.metrics or {} for item in row.evidence],
            }
            for row in rows
        ]


def _by_owner(rows: list[dict], owner: str) -> list[dict]:
    return [row for row in rows if row["created_by"] == owner]


T0 = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)


def test_both_detectors_create_incidents_in_the_same_ingestion(client):
    _post(client, T0, CLEAN_COUNTS)
    second = _post(client, T0 + timedelta(minutes=20), LOSSY_COUNTS)

    rows = _incidents(client)
    cp14 = _by_owner(rows, CP14)
    cp15 = _by_owner(rows, CP15)
    engine = _by_owner(rows, ENGINE)

    assert cp14 and cp15 and engine  # all three ran
    assert "source_silence" in cp14[0]["evidence"]
    assert "collection_loss" in engine[0]["evidence"]

    # CP-15 owns its own incident, with a valid batch and its own evidence type.
    assert len(cp15) == 1
    assert cp15[0]["batch_id"] == uuid.UUID(second["batch_id"]).hex
    assert set(cp15[0]["evidence"]) <= {"collection_loss", "transmission_loss", "processing_loss"}
    assert cp15[0]["metrics"][0]["dedup_key"].startswith(DEFAULT_PIPELINE_ID)

    # No dedup collision: three features, three incident identities.
    ids = {row["id"] for row in cp14 + cp15 + engine}
    assert len(ids) == len(cp14) + len(cp15) + len(engine)


def test_cp15_deduplicates_repeated_windows_and_recovers_its_incident(client):
    _post(client, T0, CLEAN_COUNTS)
    _post(client, T0 + timedelta(minutes=1), LOSSY_COUNTS)
    _post(client, T0 + timedelta(minutes=2), LOSSY_COUNTS)
    _post(client, T0 + timedelta(minutes=3), LOSSY_COUNTS)

    cp15 = _by_owner(_incidents(client), CP15)
    assert len(cp15) == 1  # one open incident for the same dedup_key
    incident_id = cp15[0]["id"]
    assert cp15[0]["status"] == "open"

    # Two consecutive clean windows close the stored incident.
    _post(client, T0 + timedelta(minutes=4), CLEAN_COUNTS)
    _post(client, T0 + timedelta(minutes=5), CLEAN_COUNTS)

    cp15_after = _by_owner(_incidents(client), CP15)
    assert len(cp15_after) == 1
    assert cp15_after[0]["id"] == incident_id
    assert cp15_after[0]["status"] == "closed"


def test_restart_reattaches_to_the_open_incident_instead_of_duplicating(client):
    """Simulated process restart: tracker state is lost, the row is not."""
    _post(client, T0, CLEAN_COUNTS)
    _post(client, T0 + timedelta(minutes=1), LOSSY_COUNTS)
    cp15 = _by_owner(_incidents(client), CP15)
    assert len(cp15) == 1
    incident_id = cp15[0]["id"]

    reset_trackers()  # the tracker is empty again; the database row remains

    _post(client, T0 + timedelta(minutes=2), LOSSY_COUNTS)
    _post(client, T0 + timedelta(minutes=3), LOSSY_COUNTS)

    after_restart = _by_owner(_incidents(client), CP15)
    assert len(after_restart) == 1
    assert after_restart[0]["id"] == incident_id
    assert after_restart[0]["status"] == "open"

    # Recovery after the restart still closes that original row.
    _post(client, T0 + timedelta(minutes=4), CLEAN_COUNTS)
    _post(client, T0 + timedelta(minutes=5), CLEAN_COUNTS)

    closed = _by_owner(_incidents(client), CP15)
    assert len(closed) == 1
    assert closed[0]["id"] == incident_id
    assert closed[0]["status"] == "closed"


def test_cp14_recovery_still_closes_its_incident(client):
    _post(client, T0, CLEAN_COUNTS)
    _post(client, T0 + timedelta(minutes=20), LOSSY_COUNTS)

    cp14 = _by_owner(_incidents(client), CP14)
    assert len(cp14) == 1
    assert cp14[0]["status"] == "open"

    # Normal cadence resumes: CP-14 closes its own incident.
    _post(client, T0 + timedelta(minutes=21), CLEAN_COUNTS)
    _post(client, T0 + timedelta(minutes=22), CLEAN_COUNTS)

    cp14_after = _by_owner(_incidents(client), CP14)
    assert cp14_after[0]["id"] == cp14[0]["id"]
    assert cp14_after[0]["status"] == "closed"


def test_detectors_fail_independently(client, monkeypatch):
    from app.logguard.api import telemetry as telemetry_api

    # CP-15 failure: the batch is still accepted and CP-14 still runs.
    def boom(*args, **kwargs):
        raise RuntimeError("cp15 exploded")

    monkeypatch.setattr(telemetry_api, "drain_discrepancy_jobs", boom)
    _post(client, T0, CLEAN_COUNTS)
    _post(client, T0 + timedelta(minutes=20), LOSSY_COUNTS)
    assert any(row["created_by"] == CP14 for row in _incidents(client))
    assert not any(row["created_by"] == CP15 for row in _incidents(client))

    # CP-14 failure: the batch is still accepted and CP-15 still runs.
    monkeypatch.undo()
    reset_trackers()

    def boom14(*args, **kwargs):
        raise RuntimeError("cp14 exploded")

    cp14_before = len(_by_owner(_incidents(client), CP14))
    cp15_before = len(_by_owner(_incidents(client), CP15))

    monkeypatch.setattr(telemetry_api, "evaluate_source_disappearance", boom14)
    _post(client, T0 + timedelta(minutes=40), CLEAN_COUNTS)
    _post(client, T0 + timedelta(minutes=60), LOSSY_COUNTS)

    assert len(_by_owner(_incidents(client), CP15)) > cp15_before
    assert len(_by_owner(_incidents(client), CP14)) == cp14_before


def test_cp15_api_endpoints_expose_views_and_incidents(client):
    _post(client, T0, CLEAN_COUNTS)
    _post(client, T0 + timedelta(minutes=1), LOSSY_COUNTS)

    views = client.get("/api/v1/pipeline-discrepancies")
    assert views.status_code == 200, views.text
    body = views.json()
    assert len(body) == 1
    assert body[0]["source_id"] == "app-1"
    assert body[0]["state"] == "confirmed"
    assert body[0]["first_discrepancy_stage"] == "collector"
    assert body[0]["incident_id"]

    incidents = client.get("/api/v1/pipeline-discrepancies/incidents")
    assert incidents.status_code == 200, incidents.text
    cp15 = incidents.json()
    assert len(cp15) == 1
    assert cp15[0]["dedup_key"].startswith(DEFAULT_PIPELINE_ID)
    assert cp15[0]["status"] == "open"

    one_source = client.get("/api/v1/pipeline-discrepancies/sources/app-1")
    assert one_source.status_code == 200
    assert one_source.json()["source_id"] == "app-1"

    missing = client.get("/api/v1/pipeline-discrepancies/sources/nope")
    assert missing.status_code == 200
    assert missing.json() is None


def test_telemetry_response_contract_is_unchanged(client):
    accepted = _post(client, T0, CLEAN_COUNTS)
    assert set(accepted) == {"batch_id", "ingestion_time", "source", "source_id", "count"}
    assert accepted["count"] == 1

    # The frozen incident list/detail contracts still answer.
    assert client.get("/api/v1/incidents").status_code == 200
    assert client.get("/api/v1/dashboard/summary").status_code == 200
