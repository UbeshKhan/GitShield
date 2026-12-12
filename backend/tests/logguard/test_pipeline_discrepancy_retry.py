"""CP-16.3.1 regression: durable retry/outbox for discrepancy processing."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app.logguard.api.dependencies import rate_limiter
from app.logguard.config import get_settings
from app.logguard.detection.discrepancy.jobs import DiscrepancyJobStore
from app.logguard.detection.pipeline_discrepancies import drain_discrepancy_jobs, reset_trackers
from app.logguard.ingestion.ingestion import IngestionService
from app.logguard.ingestion.normalizer import normalize_batch
from app.logguard.main import create_app
from app.logguard.storage.database import init_db, make_engine, make_session_factory, session_scope
from app.logguard.storage.models import IncidentRow
from app.logguard.storage.repository import StorageRepository
from fastapi.testclient import TestClient

TEST_KEY = "11111111-2222-4333-8444-555555555555"
HEADERS = {"X-API-KEY": TEST_KEY}
PIPELINE_ID = uuid.UUID("550e8400-e29b-41d4-a716-446655440010")
CP15 = "system:pipeline-discrepancy"
CLEAN = {"generated": 1000, "collected": 1000, "transmitted": 1000, "processed": 1000, "stored": 1000}
LOSSY = {"generated": 1000, "collected": 800, "transmitted": 800, "processed": 800, "stored": 800}
T0 = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("API_AUTH_KEY", TEST_KEY)
    get_settings.cache_clear()
    rate_limiter.reset()
    reset_trackers()
    engine = make_engine(f"sqlite:///{tmp_path / 'retry.db'}")
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        StorageRepository(session).ensure_default_pipeline()
    app = create_app()
    app.state.engine = engine
    app.state.session_factory = factory
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    reset_trackers()
    get_settings.cache_clear()


def _stamp(start: datetime) -> str:
    return start.isoformat().replace("+00:00", "Z")


def _event(stamp: str) -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "stage": "collector",
        "timestamp": stamp,
        "payload": {"level": "INFO", "message": "ok"},
        "status": "processed",
        "error": None,
    }


def _batch(start: datetime, counts: dict) -> dict:
    stamp = _stamp(start)
    return normalize_batch(
        {
            "batch_id": str(uuid.uuid4()),
            "ingestion_time": stamp,
            "source": "collector-1",
            "source_id": "app-1",
            "events": [_event(stamp)],
            "metadata": {"stage_counts": counts, "window_start": stamp, "window_end": stamp},
        }
    )


def _post(client, start: datetime, counts: dict) -> dict:
    stamp = _stamp(start)
    payload = {
        "batch_id": str(uuid.uuid4()),
        "ingestion_time": stamp,
        "source": "collector-1",
        "source_id": "app-1",
        "events": [_event(stamp)],
        "metadata": {"stage_counts": counts, "window_start": stamp, "window_end": stamp},
    }
    r = client.post("/api/v1/telemetry/batches", json=payload, headers=HEADERS)
    assert r.status_code == 201, r.text
    return r.json()


def _jobs(client):
    with session_scope(client.app.state.session_factory) as session:
        return DiscrepancyJobStore(session).list_jobs()


def _cp15(client):
    with session_scope(client.app.state.session_factory) as session:
        return session.query(IncidentRow).filter(IncidentRow.created_by == CP15).all()


def test_lock_timeout_creates_pending_job_and_retry_succeeds(client, monkeypatch):
    _post(client, T0, CLEAN)
    # Simulate lock timeout during CP-15 processing: batch+job commit succeeds,
    # but discrepancy state application fails transiently.
    from app.logguard.detection import pipeline_discrepancies as mod
    from sqlalchemy.exc import OperationalError

    real = mod._apply_observation
    calls = {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OperationalError("BEGIN IMMEDIATE", {}, Exception("database is locked"))
        return real(*a, **k)

    monkeypatch.setattr(mod, "_apply_observation", flaky)
    monkeypatch.setenv("DISCREPANCY_JOB_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("DISCREPANCY_JOB_RETRY_DELAY_SECONDS", "60")  # keep pending for assertion
    get_settings.cache_clear()

    accepted = _post(client, T0 + timedelta(minutes=1), LOSSY)
    assert accepted["batch_id"]
    jobs = _jobs(client)
    assert len(jobs) == 2
    lossy_job = sorted(jobs, key=lambda j: j.created_at)[-1]
    assert lossy_job.status == "pending"
    assert lossy_job.attempts == 1
    assert "locked" in (lossy_job.last_error or "").lower()

    # Batch is committed and job is durable; retry drain succeeds.
    monkeypatch.setattr(mod, "_apply_observation", real)
    monkeypatch.setenv("DISCREPANCY_JOB_RETRY_DELAY_SECONDS", "0")
    get_settings.cache_clear()
    with session_scope(client.app.state.session_factory) as session:
        for row in DiscrepancyJobStore(session).list_jobs():
            if row.status == "pending":
                row.next_attempt_at = datetime(2000, 1, 1)
        session.commit()
    drain_discrepancy_jobs(client.app.state.engine, limit=10)
    assert all(j.status == "completed" for j in _jobs(client))
    assert len(_cp15(client)) == 1


def test_pending_job_survives_restart(client):
    _post(client, T0, CLEAN)
    db_path = client.app.state.engine.url.database
    engine = make_engine(f"sqlite:///{db_path}")
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        batch = _batch(T0 + timedelta(minutes=1), LOSSY)
        IngestionService(session).ingest_batch(batch)
        DiscrepancyJobStore(session).enqueue_if_missing(
            batch_id=batch.batch_id, pipeline_id=PIPELINE_ID, max_attempts=5
        )
    reset_trackers()  # restart
    drain_discrepancy_jobs(engine, limit=10)
    with session_scope(factory) as session:
        jobs = DiscrepancyJobStore(session).list_jobs()
        assert len(jobs) == 2
        assert all(j.status == "completed" for j in jobs)
        incidents = session.query(IncidentRow).filter(IncidentRow.created_by == CP15).all()
        assert len(incidents) == 1


def test_expired_lease_is_reclaimed(client):
    _post(client, T0, CLEAN)
    engine = client.app.state.engine
    factory = client.app.state.session_factory
    with session_scope(factory) as session:
        batch = _batch(T0 + timedelta(minutes=1), LOSSY)
        IngestionService(session).ingest_batch(batch)
        job = DiscrepancyJobStore(session).enqueue_if_missing(
            batch_id=batch.batch_id, pipeline_id=PIPELINE_ID, max_attempts=5
        )
        job.status = "processing"
        job.claimed_by = "dead-worker"
        job.claimed_at = datetime(2026, 1, 1)
        job.lease_expires_at = datetime(2026, 1, 1)
        job.attempts = 1
        session.flush()
    reset_trackers()
    drain_discrepancy_jobs(engine, limit=10)
    with session_scope(factory) as session:
        jobs = DiscrepancyJobStore(session).list_jobs()
        assert any(j.status == "completed" and j.batch_id == batch.batch_id.hex for j in jobs)
        incidents = session.query(IncidentRow).filter(IncidentRow.created_by == CP15).all()
        assert len(incidents) == 1


def test_retry_exhaustion_marks_terminal_failure(client, monkeypatch):
    _post(client, T0, CLEAN)
    from app.logguard.detection import pipeline_discrepancies as mod

    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(mod, "_apply_observation", boom)
    monkeypatch.setenv("DISCREPANCY_JOB_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("DISCREPANCY_JOB_RETRY_DELAY_SECONDS", "0")
    get_settings.cache_clear()
    engine = client.app.state.engine
    factory = client.app.state.session_factory
    with session_scope(factory) as session:
        batch = _batch(T0 + timedelta(minutes=1), LOSSY)
        IngestionService(session).ingest_batch(batch)
        DiscrepancyJobStore(session).enqueue_if_missing(
            batch_id=batch.batch_id, pipeline_id=PIPELINE_ID, max_attempts=2
        )
    drain_discrepancy_jobs(engine, limit=10)
    drain_discrepancy_jobs(engine, limit=10)
    with session_scope(factory) as session:
        jobs = [j for j in DiscrepancyJobStore(session).list_jobs() if j.max_attempts == 2]
        assert len(jobs) == 1
        assert jobs[0].status == "failed"
        assert jobs[0].attempts == 2
        assert "boom" in (jobs[0].last_error or "")


def test_duplicate_enqueue_and_idempotent_processing(client):
    _post(client, T0, CLEAN)
    _post(client, T0 + timedelta(minutes=1), LOSSY)
    drain_discrepancy_jobs(client.app.state.engine, limit=20)
    drain_discrepancy_jobs(client.app.state.engine, limit=20)
    with session_scope(client.app.state.session_factory) as session:
        jobs = DiscrepancyJobStore(session).list_jobs()
        assert len(jobs) == 2
        assert all(j.status == "completed" for j in jobs)
        incidents = session.query(IncidentRow).filter(IncidentRow.created_by == CP15).all()
        assert len(incidents) == 1
