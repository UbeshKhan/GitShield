"""CP-16.3 tests: multi-worker safety for pipeline discrepancy state.

These tests use real separate processes on one SQLite file (the deployment
shape a multi-worker server has) and real database transactions. They check the
guarantees CP-16.3 adds:

* a duplicate window from two workers is one row (idempotency);
* no worker loses another worker's counter update;
* a concurrent recovery and discrepancy never lose a window, and the state row
  and the frozen incident row always agree;
* the read-only API answers with another worker's state;
* lock contention is bounded and never drops a telemetry batch;
* a restart after multi-worker traffic continues the same incident.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.logguard.api.dependencies import rate_limiter
from app.logguard.config import get_settings
from app.logguard.detection.discrepancy.store import DiscrepancyStore
from app.logguard.detection.pipeline_discrepancies import (
    reset_trackers,
)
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
PIPELINE_ID = uuid.UUID("550e8400-e29b-41d4-a716-446655440010")
CP15 = "system:pipeline-discrepancy"
BACKEND_DIR = Path(__file__).resolve().parents[2]
PROBE = Path(__file__).resolve().parent / "multiworker_probe.py"

CLEAN = {
    "generated": 1000,
    "collected": 1000,
    "transmitted": 1000,
    "processed": 1000,
    "stored": 1000,
}
LOSSY = {
    "generated": 1000,
    "collected": 800,
    "transmitted": 800,
    "processed": 800,
    "stored": 800,
}
T0 = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


@pytest.fixture()
def db_path(tmp_path, monkeypatch):
    monkeypatch.setenv("API_AUTH_KEY", TEST_KEY)
    get_settings.cache_clear()
    rate_limiter.reset()
    reset_trackers()

    path = tmp_path / "multiworker.db"
    engine = make_engine(f"sqlite:///{path}")
    init_db(engine)
    with session_scope(make_session_factory(engine)) as session:
        StorageRepository(session).ensure_default_pipeline()
    yield path
    reset_trackers()
    get_settings.cache_clear()


def _post(client, start: datetime, counts: dict, source_id: str = "app-1") -> None:
    stamp = start.isoformat().replace("+00:00", "Z")
    payload = {
        "batch_id": str(uuid.uuid4()),
        "ingestion_time": stamp,
        "source": "collector-1",
        "source_id": source_id,
        "events": [
            {
                "event_id": str(uuid.uuid4()),
                "stage": "collector",
                "timestamp": stamp,
                "payload": {"level": "INFO", "message": "ok"},
                "status": "processed",
                "error": None,
            }
        ],
        "metadata": {
            "stage_counts": counts,
            "window_start": stamp,
            "window_end": stamp,
        },
    }
    response = client.post("/api/v1/telemetry/batches", json=payload, headers=HEADERS)
    assert response.status_code == 201, response.text


def _client(db_path: Path) -> TestClient:
    engine = make_engine(f"sqlite:///{db_path}")
    app = create_app()
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    return TestClient(app, raise_server_exceptions=False)


def _spec(posts: list[dict]) -> str:
    return json.dumps(
        {"api_key": TEST_KEY, "posts": posts, "env": {}},
        separators=(",", ":"),
    )


def _run_workers(db_path: Path, specs: list[str], timeout: float = 120.0):
    env = {**os.environ, "PYTHONPATH": str(BACKEND_DIR)}
    env.pop("DATABASE_URL", None)
    env.pop("LOGGUARD_DATABASE_URL", None)
    procs = [
        subprocess.Popen(
            [sys.executable, str(PROBE), str(db_path), spec],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for spec in specs
    ]
    results = []
    for proc in procs:
        out, err = proc.communicate(timeout=timeout)
        assert proc.returncode == 0, f"worker failed: {err[-3000:]}"
        line = [item for item in out.splitlines() if item.startswith("{")][-1]
        results.append(json.loads(line))
    return results


def _windows(db_path: Path) -> list:
    with session_scope(make_session_factory(make_engine(f"sqlite:///{db_path}"))) as s:
        return DiscrepancyStore(s).load_windows(PIPELINE_ID)


def _state(db_path: Path):
    with session_scope(make_session_factory(make_engine(f"sqlite:///{db_path}"))) as s:
        store = DiscrepancyStore(s)
        state_rows = store.load_incidents(PIPELINE_ID)
        frozen = [
            row
            for row in s.query(IncidentRow).filter(IncidentRow.created_by == CP15).all()
        ]
        return {
            "version": store.version(PIPELINE_ID),
            "states": state_rows,
            "frozen": [
                {
                    "id": row.id,
                    "status": row.status,
                    "priority": row.priority,
                }
                for row in frozen
            ],
        }


def _post_payload(start: datetime, counts: dict) -> dict:
    return {
        "window_start": start.isoformat(),
        "counts": counts,
        "source_id": "app-1",
    }


# ---------------------------------------------------------------------------
# Multi-process: idempotency
# ---------------------------------------------------------------------------


def test_same_window_from_three_workers_is_one_row(db_path):
    with _client(db_path) as client:
        _post(client, T0, CLEAN)

    same_window = T0 + timedelta(minutes=1)
    specs = [
        _spec([_post_payload(same_window, LOSSY)]),
        _spec([_post_payload(same_window, {**LOSSY, "generated": 2000})]),
        _spec([_post_payload(same_window, LOSSY)]),
    ]
    results = _run_workers(db_path, specs)
    assert [item["statuses"] for item in results] == [[201], [201], [201]]

    windows = _windows(db_path)
    assert len(windows) == 2  # baseline + one merged window
    merged = [item for item in windows if item.window_start == same_window]
    assert len(merged) == 1
    assert merged[0].counts["generated"] == 2000  # merge-max, never last-writer
    assert merged[0].counts["collected"] == 800

    state = _state(db_path)
    assert len(state["states"]) == 1
    assert len(state["frozen"]) == 1
    # Three serialized CP-15 units, three version bumps: none was lost.
    assert state["version"] == 4


# ---------------------------------------------------------------------------
# Multi-process: no lost updates
# ---------------------------------------------------------------------------


def test_three_workers_do_not_lose_counter_updates(db_path):
    with _client(db_path) as client:
        _post(client, T0, CLEAN)

    specs = []
    for worker in range(3):
        posts = [
            _post_payload(T0 + timedelta(minutes=1 + worker * 3 + index), LOSSY)
            for index in range(3)
        ]
        specs.append(_spec(posts))

    results = _run_workers(db_path, specs)
    assert all(item["statuses"] == [201, 201, 201] for item in results)

    windows = _windows(db_path)
    assert len(windows) == 10  # 1 clean + 9 lossy, no lost or duplicated window
    state = _state(db_path)
    assert len(state["states"]) == 1
    incident, row_id = state["states"][0]
    # Every lossy window was seen by the last committed worker.
    assert incident.occurrence_count == 9
    assert incident.status == "open"
    assert len(state["frozen"]) == 1 and state["frozen"][0]["status"] == "open"
    assert row_id == state["frozen"][0]["id"]
    # 1 baseline + 9 lossy transactions.
    assert state["version"] == 10


# ---------------------------------------------------------------------------
# Multi-process: concurrent recovery and discrepancy
# ---------------------------------------------------------------------------


def test_concurrent_recovery_and_discrepancy_runs_stay_consistent(db_path):
    with _client(db_path) as client:
        _post(client, T0, CLEAN)
        _post(client, T0 + timedelta(minutes=1), LOSSY)  # incident opens

    recovery = _spec(
        [_post_payload(T0 + timedelta(minutes=minute), CLEAN) for minute in (2, 3)]
    )
    discrepancy = _spec(
        [_post_payload(T0 + timedelta(minutes=minute), LOSSY) for minute in (4, 5)]
    )
    results = _run_workers(db_path, [recovery, discrepancy])
    assert all(item["statuses"] == [201, 201] for item in results)

    windows = _windows(db_path)
    assert len(windows) == 6  # both events stored, neither lost the other

    state = _state(db_path)
    assert len(state["states"]) == 1  # one dedup identity, one state row
    incident, row_id = state["states"][0]
    assert state["version"] == 6  # every unit committed exactly once

    open_rows = [row for row in state["frozen"] if row["status"] == "open"]
    assert len(open_rows) <= 1
    if incident.status == "open":
        assert open_rows and open_rows[0]["id"] == row_id
    else:
        # A recurrence after recovery is a new incident in CP-15 semantics, so
        # at most one later open row may exist and it must be this identity.
        assert not open_rows or open_rows[0]["id"] == row_id


def test_restart_after_multiworker_traffic_continues_the_same_incident(db_path):
    with _client(db_path) as client:
        _post(client, T0, CLEAN)

    specs = [
        _spec([_post_payload(T0 + timedelta(minutes=1 + index), LOSSY)])
        for index in range(2)
    ]
    _run_workers(db_path, specs)

    before = _state(db_path)
    incident, row_id = before["states"][0]

    # A fresh worker process: no in-memory state, the durable state remains.
    reset_trackers()
    with _client(db_path) as client:
        _post(client, T0 + timedelta(minutes=4), LOSSY)

    after = _state(db_path)
    assert len(after["states"]) == 1
    resumed, resumed_row = after["states"][0]
    assert resumed_row == row_id  # the same frozen incident row, no duplicate
    assert resumed.occurrence_count == 3
    assert len(after["frozen"]) == 1 and after["frozen"][0]["status"] == "open"
    assert after["version"] == before["version"] + 1


# ---------------------------------------------------------------------------
# Read path and lock contention (in-process, real transactions)
# ---------------------------------------------------------------------------


def test_read_api_reflects_state_written_by_another_worker(db_path):
    with _client(db_path) as client:
        _post(client, T0, CLEAN)
        _post(client, T0 + timedelta(minutes=1), LOSSY)

    # Another worker process would see the same durable state and nothing in
    # its own memory.
    reset_trackers()
    with _client(db_path) as client:
        views = client.get("/api/v1/pipeline-discrepancies").json()
        incidents = client.get("/api/v1/pipeline-discrepancies/incidents").json()

    assert len(views) == 1 and views[0]["source_id"] == "app-1"
    assert views[0]["state"] == "confirmed"
    assert len(incidents) == 1 and incidents[0]["status"] == "open"


def test_write_lock_timeout_is_bounded_and_keeps_the_batch(db_path, monkeypatch):
    from app.logguard.detection.pipeline_discrepancies import (
        drain_discrepancy_jobs,
        enqueue_discrepancy_job,
    )
    from app.logguard.ingestion.ingestion import IngestionService
    from app.logguard.ingestion.normalizer import normalize_batch

    monkeypatch.setenv("DISCREPANCY_STATE_SYNC_TIMEOUT_SECONDS", "0.2")
    monkeypatch.setenv("DISCREPANCY_STATE_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("DISCREPANCY_JOB_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("DISCREPANCY_JOB_RETRY_DELAY_SECONDS", "0")
    get_settings.cache_clear()

    start = T0 + timedelta(minutes=1)
    stamp = start.isoformat().replace("+00:00", "Z")
    payload = {
        "batch_id": str(uuid.uuid4()),
        "ingestion_time": stamp,
        "source": "collector-1",
        "source_id": "app-1",
        "events": [
            {
                "event_id": str(uuid.uuid4()),
                "stage": "collector",
                "timestamp": stamp,
                "payload": {"level": "INFO", "message": "ok"},
                "status": "processed",
                "error": None,
            }
        ],
        "metadata": {
            "stage_counts": LOSSY,
            "window_start": stamp,
            "window_end": stamp,
        },
    }
    batch = normalize_batch(payload)
    engine = make_engine(f"sqlite:///{db_path}")
    factory = make_session_factory(engine)
    # Batch + durable job committed in same tx (the CP-16.3.1 guarantee).
    with session_scope(factory) as session:
        IngestionService(session).ingest_batch(batch)
        enqueue_discrepancy_job(session, batch.batch_id, PIPELINE_ID)

    # Another worker holds the write lock during drain/processing.
    holder = sqlite3.connect(str(db_path), timeout=0)
    holder.execute("BEGIN IMMEDIATE")
    try:
        started = time.monotonic()
        drain_discrepancy_jobs(engine, limit=10)  # bounded; job remains retryable
        elapsed = time.monotonic() - started
        assert elapsed < 10.0
    finally:
        holder.rollback()
        holder.close()

    # Batch and durable job remain; discrepancy state was not half-written.
    with session_scope(factory) as session:
        from app.logguard.detection.discrepancy.jobs import DiscrepancyJobStore
        from app.logguard.storage.models import TelemetryBatchRow
        assert session.get(TelemetryBatchRow, batch.batch_id.hex) is not None
        jobs = DiscrepancyJobStore(session).list_jobs()
        assert len(jobs) == 1
        assert jobs[0].status in {"pending", "processing", "failed"}
    assert _windows(db_path) == []

    # Retry/next drain succeeds after lock is released.
    drain_discrepancy_jobs(engine, limit=10)
    assert len(_windows(db_path)) == 1
    with session_scope(factory) as session:
        from app.logguard.detection.discrepancy.jobs import DiscrepancyJobStore
        jobs = DiscrepancyJobStore(session).list_jobs()
        assert len(jobs) == 1 and jobs[0].status == "completed"


def test_migration_adds_the_coordination_table() -> None:
    versions = BACKEND_DIR / "app" / "logguard" / "alembic" / "versions"
    text = (
        versions / "c7d2e9f13a04_pipeline_discrepancy_coordination.py"
    ).read_text(encoding="utf-8")
    assert "pipeline_discrepancy_state" in text
    assert "down_revision: Union[str, None] = 'b3e8c1a5d7f2'" in text
