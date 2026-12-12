"""CP-16.2 tests: durable, bounded pipeline discrepancy state.

Every test drives the real ingestion endpoint (frozen detector -> CP-14 ->
CP-15), then inspects the durable `pipeline_discrepancy_*` tables.

A "restart" here means: the process-wide tracker map is dropped, the database
stays. The next batch must rehydrate the tracker from the tables.
"""
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.logguard.api.dependencies import rate_limiter
from app.logguard.config import get_settings
from app.logguard.detection.discrepancy.adapter import window_observation_from_batch
from app.logguard.detection.discrepancy.store import DiscrepancyStore
from app.logguard.detection.pipeline_discrepancies import (
    get_tracker,
    reset_trackers,
    warm_trackers,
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
DEFAULT_PIPELINE_ID = uuid.UUID("550e8400-e29b-41d4-a716-446655440010")
CP15 = "system:pipeline-discrepancy"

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

T0 = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)


@pytest.fixture()
def app_client(tmp_path, monkeypatch):
    monkeypatch.setenv("API_AUTH_KEY", TEST_KEY)
    get_settings.cache_clear()
    rate_limiter.reset()
    reset_trackers()

    engine = make_engine(f"sqlite:///{tmp_path / 'persistence.db'}")
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        StorageRepository(session).ensure_default_pipeline()

    app = create_app()
    app.state.engine = engine
    app.state.session_factory = factory
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    reset_trackers()
    get_settings.cache_clear()


def _event(ts: str) -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "stage": "collector",
        "timestamp": ts,
        "payload": {"level": "INFO", "message": "ok"},
        "status": "processed",
        "error": None,
    }


def _post(
    client, ts: datetime, counts: dict, source_id: str = "app-1"
) -> dict:
    stamp = ts.isoformat().replace("+00:00", "Z")
    payload = {
        "batch_id": str(uuid.uuid4()),
        "ingestion_time": stamp,
        "source": "collector-1",
        "source_id": source_id,
        "events": [_event(stamp)],
        "metadata": {"stage_counts": counts},
    }
    response = client.post("/api/v1/telemetry/batches", json=payload, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def _post_window(client, start: datetime, counts: dict, source_id: str = "app-1") -> dict:
    """Post a batch for an explicit window (same start = same window)."""
    stamp = start.isoformat().replace("+00:00", "Z")
    payload = {
        "batch_id": str(uuid.uuid4()),
        "ingestion_time": stamp,
        "source": "collector-1",
        "source_id": source_id,
        "events": [_event(stamp)],
        "metadata": {
            "stage_counts": counts,
            "window_start": stamp,
            "window_end": stamp,
        },
    }
    response = client.post("/api/v1/telemetry/batches", json=payload, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def _cp15_rows(client) -> list[dict]:
    factory = client.app.state.session_factory
    with session_scope(factory) as session:
        rows = (
            session.query(IncidentRow)
            .filter(IncidentRow.created_by == CP15)
            .order_by(IncidentRow.detected_at)
            .all()
        )
        return [
            {"id": row.id, "status": row.status, "priority": row.priority}
            for row in rows
        ]


def _window_count(client, source_id: str | None = None) -> int:
    factory = client.app.state.session_factory
    with session_scope(factory) as session:
        return DiscrepancyStore(session).count_windows(DEFAULT_PIPELINE_ID, source_id)


def _restart() -> None:
    """Simulate a process restart: memory is gone, the database remains."""
    reset_trackers()


# ---------------------------------------------------------------------------
# Restart behaviour
# ---------------------------------------------------------------------------


def test_windows_and_recovery_survive_restart(app_client):
    """A recovery run keeps counting across a restart; no new incident."""
    _post(app_client, T0, CLEAN)
    _post(app_client, T0 + timedelta(minutes=1), LOSSY)
    _post(app_client, T0 + timedelta(minutes=2), CLEAN)  # recovery window 1 of 2
    assert _window_count(app_client) == 3

    rows = _cp15_rows(app_client)
    assert len(rows) == 1 and rows[0]["status"] == "open"
    incident_id = rows[0]["id"]

    _restart()
    assert _window_count(app_client) == 3  # rows are durable

    # One more clean window completes recovery: 2/2, not 1/2.
    _post(app_client, T0 + timedelta(minutes=3), CLEAN)

    after = _cp15_rows(app_client)
    assert len(after) == 1  # no duplicate incident
    assert after[0]["id"] == incident_id
    assert after[0]["status"] == "closed"


def test_restart_during_active_discrepancy_keeps_the_same_incident(app_client):
    _post(app_client, T0, CLEAN)
    _post(app_client, T0 + timedelta(minutes=1), LOSSY)
    _post(app_client, T0 + timedelta(minutes=2), LOSSY)

    rows = _cp15_rows(app_client)
    assert len(rows) == 1
    incident_id = rows[0]["id"]

    _restart()
    _post(app_client, T0 + timedelta(minutes=3), LOSSY)
    _post(app_client, T0 + timedelta(minutes=4), LOSSY)

    after_restart = _cp15_rows(app_client)
    assert len(after_restart) == 1
    assert after_restart[0]["id"] == incident_id
    assert after_restart[0]["status"] == "open"

    # Persistence counters resumed: 5 lossy windows in the run, not 2.
    incidents = app_client.get("/api/v1/pipeline-discrepancies/incidents").json()
    assert len(incidents) == 1
    assert incidents[0]["dedup_key"].startswith(str(DEFAULT_PIPELINE_ID))
    assert incidents[0]["occurrence_count"] >= 4

    _post(app_client, T0 + timedelta(minutes=5), CLEAN)
    _post(app_client, T0 + timedelta(minutes=6), CLEAN)
    closed = _cp15_rows(app_client)
    assert len(closed) == 1 and closed[0]["id"] == incident_id
    assert closed[0]["status"] == "closed"


def test_restarted_process_serves_stored_windows_before_new_traffic(app_client):
    _post(app_client, T0, CLEAN)
    _post(app_client, T0 + timedelta(minutes=1), LOSSY)
    _restart()

    # CP-16.3: a worker with no in-memory state still answers from the durable
    # state, because another worker may have ingested the newest batches.
    views = app_client.get("/api/v1/pipeline-discrepancies").json()
    assert len(views) == 1 and views[0]["state"] == "confirmed"

    factory = app_client.app.state.session_factory
    with session_scope(factory) as session:
        assert warm_trackers(session) == 1

    views = app_client.get("/api/v1/pipeline-discrepancies").json()
    assert len(views) == 1
    assert views[0]["source_id"] == "app-1"
    assert views[0]["state"] == "confirmed"  # warm start is idempotent

    incidents = app_client.get("/api/v1/pipeline-discrepancies/incidents").json()
    assert len(incidents) == 1 and incidents[0]["status"] == "open"


# ---------------------------------------------------------------------------
# Isolation
# ---------------------------------------------------------------------------


def test_sources_are_isolated_across_restart(app_client):
    _post(app_client, T0, CLEAN, source_id="app-1")
    _post(app_client, T0 + timedelta(minutes=1), LOSSY, source_id="app-1")
    _post(app_client, T0 + timedelta(minutes=1), CLEAN, source_id="app-2")
    _post(app_client, T0 + timedelta(minutes=2), CLEAN, source_id="app-2")

    _restart()
    # More clean traffic from the healthy source must not close app-1.
    _post(app_client, T0 + timedelta(minutes=3), CLEAN, source_id="app-2")
    _post(app_client, T0 + timedelta(minutes=4), CLEAN, source_id="app-2")

    rows = _cp15_rows(app_client)
    assert len(rows) == 1 and rows[0]["status"] == "open"
    assert _window_count(app_client, "app-1") == 2
    assert _window_count(app_client, "app-2") == 4


def test_pipelines_are_isolated_in_the_store(app_client):
    from app.logguard.models.telemetry import TelemetryBatch

    other = uuid.uuid4()
    factory = app_client.app.state.session_factory
    with session_scope(factory) as session:
        store = DiscrepancyStore(session)
        for pipeline_id, source_id in (
            (DEFAULT_PIPELINE_ID, "app-1"),
            (other, "app-9"),
        ):
            observed = window_observation_from_batch(
                TelemetryBatch(
                    batch_id=uuid.uuid4(),
                    ingestion_time=T0,
                    source="collector-1",
                    source_id=source_id,
                    events=[],
                    metadata={"stage_counts": CLEAN},
                ),
                pipeline_id=pipeline_id,
            )
            store.save_window(observed)
        assert store.count_windows(DEFAULT_PIPELINE_ID) == 1
        assert store.count_windows(other) == 1
        assert [item.source_id for item in store.load_windows(other)] == ["app-9"]


# ---------------------------------------------------------------------------
# Duplicate batches
# ---------------------------------------------------------------------------


def test_duplicate_window_delivery_merges_and_does_not_corrupt_counters(app_client):
    _post_window(app_client, T0, CLEAN)
    _post_window(app_client, T0 + timedelta(minutes=1), LOSSY)
    # Re-deliveries of the same window: no second window, no second incident.
    _post_window(app_client, T0 + timedelta(minutes=1), LOSSY)
    _post_window(app_client, T0 + timedelta(minutes=1), LOSSY)

    assert _window_count(app_client) == 2
    assert len(_cp15_rows(app_client)) == 1

    # A late, lower sample never lowers a merge-max counter.
    _post_window(
        app_client,
        T0 + timedelta(minutes=1),
        {**LOSSY, "generated": 500, "collected": 400},
    )
    factory = app_client.app.state.session_factory
    with session_scope(factory) as session:
        windows = DiscrepancyStore(session).load_windows(DEFAULT_PIPELINE_ID)
    retried = [item for item in windows if item.window_start == T0 + timedelta(minutes=1)]
    assert len(retried) == 1
    assert retried[0].counts["generated"] == 1000
    assert retried[0].counts["collected"] == 800


# ---------------------------------------------------------------------------
# Retention
# ---------------------------------------------------------------------------


def test_retention_caps_windows_per_source(app_client, monkeypatch):
    monkeypatch.setenv("DISCREPANCY_MAX_WINDOWS_PER_SOURCE", "3")
    get_settings.cache_clear()
    _restart()

    for index in range(5):
        _post(app_client, T0 + timedelta(minutes=index), CLEAN)

    assert _window_count(app_client) == 3
    with session_scope(app_client.app.state.session_factory) as session:
        tracker = get_tracker(session, DEFAULT_PIPELINE_ID)
        analysis = tracker.list_analyses()[0]
    assert len(analysis.windows) == 3
    assert analysis.windows[-1].window_start == T0 + timedelta(minutes=4)


def test_retention_keeps_windows_of_an_open_incident(app_client, monkeypatch):
    # One second of logical age: every older window is normally stale.
    monkeypatch.setenv("DISCREPANCY_WINDOW_RETENTION_HOURS", "0.0003")
    get_settings.cache_clear()
    _restart()

    _post(app_client, T0, CLEAN)
    _post(app_client, T0 + timedelta(minutes=1), LOSSY)
    _post(app_client, T0 + timedelta(minutes=2), LOSSY)

    assert len(_cp15_rows(app_client)) == 1
    # The open incident protects its windows from the age rule.
    assert _window_count(app_client) == 3

    # Two clean windows close it; the next batch may then expire old windows.
    _post(app_client, T0 + timedelta(minutes=3), CLEAN)
    _post(app_client, T0 + timedelta(minutes=4), CLEAN)
    assert _cp15_rows(app_client)[0]["status"] == "closed"

    _post(app_client, T0 + timedelta(minutes=5), CLEAN)
    assert _window_count(app_client) == 1

    # Incident state rows stay: they are the durable history.
    incidents = app_client.get("/api/v1/pipeline-discrepancies/incidents").json()
    assert len(incidents) == 1


# ---------------------------------------------------------------------------
# Failures and concurrency
# ---------------------------------------------------------------------------


def test_store_failure_does_not_drop_the_batch(app_client, monkeypatch):
    from app.logguard.detection.discrepancy import store as store_module

    original = store_module.DiscrepancyStore.save_incident

    def boom(self, incident, row_id=None):
        raise RuntimeError("state store unavailable")

    monkeypatch.setattr(store_module.DiscrepancyStore, "save_incident", boom)

    _post(app_client, T0, CLEAN)
    accepted = _post(app_client, T0 + timedelta(minutes=1), LOSSY)
    assert accepted["batch_id"]  # the batch was still accepted
    assert _cp15_rows(app_client) == []  # nothing half-written
    # The window write rolled back with the savepoint, so state is consistent.
    assert _window_count(app_client) == 1

    monkeypatch.setattr(store_module.DiscrepancyStore, "save_incident", original)
    # The tracker was dropped; the next batch rehydrates and works.
    _post(app_client, T0 + timedelta(minutes=2), LOSSY)
    rows = _cp15_rows(app_client)
    assert len(rows) == 1 and rows[0]["status"] == "open"


def test_incident_state_pruning_keeps_open_and_recent_rows(app_client):
    _post(app_client, T0, CLEAN)
    _post(app_client, T0 + timedelta(minutes=1), LOSSY)
    _post(app_client, T0 + timedelta(minutes=2), CLEAN)
    _post(app_client, T0 + timedelta(minutes=3), CLEAN)

    factory = app_client.app.state.session_factory
    with session_scope(factory) as session:
        store = DiscrepancyStore(session)
        assert len(store.load_incidents(DEFAULT_PIPELINE_ID)) == 1
        # A future cutoff deletes closed rows but never an open one.
        assert store.prune_incidents(datetime(2100, 1, 1)) == 1
        assert store.load_incidents(DEFAULT_PIPELINE_ID) == []


def test_concurrent_ingestion_creates_one_incident(app_client):
    _post(app_client, T0, CLEAN)

    def send(index: int) -> int:
        stamp = T0 + timedelta(minutes=index + 1)
        payload = {
            "batch_id": str(uuid.uuid4()),
            "ingestion_time": stamp.isoformat().replace("+00:00", "Z"),
            "source": "collector-1",
            "source_id": "app-1",
            "events": [_event(stamp.isoformat().replace("+00:00", "Z"))],
            "metadata": {
                "stage_counts": LOSSY,
                "window_start": stamp.isoformat().replace("+00:00", "Z"),
                "window_end": stamp.isoformat().replace("+00:00", "Z"),
            },
        }
        response = app_client.post(
            "/api/v1/telemetry/batches", json=payload, headers=HEADERS
        )
        return response.status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(send, range(4)))

    assert statuses == [201, 201, 201, 201]
    rows = _cp15_rows(app_client)
    assert len(rows) == 1
    assert _window_count(app_client) == 5


def test_migration_file_exists() -> None:
    versions = Path(__file__).resolve().parents[2] / "app" / "logguard" / "alembic" / "versions"
    text = (versions / "b3e8c1a5d7f2_persist_pipeline_discrepancy_state.py").read_text(
        encoding="utf-8"
    )
    assert "pipeline_discrepancy_windows" in text
    assert "pipeline_discrepancy_incidents" in text
    assert "down_revision: Union[str, None] = '94b16d4e514d'" in text
