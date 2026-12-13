"""Regression test for idle expiration and thundering herd."""
import uuid
import pytest
from datetime import UTC, datetime, timedelta
from app.logguard.detection.discrepancy.jobs import DiscrepancyJobStore
from app.logguard.detection.pipeline_discrepancies import drain_discrepancy_jobs, enqueue_discrepancy_job, reset_trackers
from app.logguard.ingestion.ingestion import IngestionService
from app.logguard.ingestion.normalizer import normalize_batch
from app.logguard.storage.database import init_db, make_engine, make_session_factory, session_scope
from app.logguard.storage.repository import StorageRepository

PIPELINE_ID = uuid.UUID("550e8400-e29b-41d4-a716-446655440010")
T0 = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)
LOSSY = {"generated": 1000, "collected": 800, "transmitted": 800, "processed": 800, "stored": 800}

def _mk(start, counts):
    stamp = start.isoformat().replace("+00:00", "Z")
    return normalize_batch({
        "batch_id": str(uuid.uuid4()),
        "ingestion_time": stamp,
        "source": "collector-1",
        "source_id": "app-1",
        "events": [{"event_id": str(uuid.uuid4()), "stage": "collector", "timestamp": stamp, "payload": {"level": "INFO", "message": "ok"}, "status": "processed", "error": None}],
        "metadata": {"stage_counts": counts, "window_start": stamp, "window_end": stamp},
    })

def test_idle_reclamation_without_new_traffic(tmp_path):
    # Setup
    db_path = tmp_path / "idle.db"
    engine = make_engine(f"sqlite:///{db_path}")
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        StorageRepository(session).ensure_default_pipeline()
    reset_trackers()

    batch = _mk(T0, LOSSY)
    with session_scope(factory) as session:
        IngestionService(session).ingest_batch(batch)
        enqueue_discrepancy_job(session, batch.batch_id, PIPELINE_ID)
        # Manually set to processing with expired lease
        job = DiscrepancyJobStore(session).list_jobs()[0]
        job.status = "processing"
        job.lease_expires_at = datetime(2000, 1, 1)
        session.flush()

    # Verify reclamation works WITHOUT any new ingestion traffic
    stats = drain_discrepancy_jobs(engine, limit=10)
    assert stats["claimed"] == 1
    assert stats["completed"] == 1

def test_thundering_herd_concurrent_claims(tmp_path):
    # Setup
    db_path = tmp_path / "herd.db"
    engine = make_engine(f"sqlite:///{db_path}")
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        StorageRepository(session).ensure_default_pipeline()
    reset_trackers()

    # Enqueue 5 jobs
    for i in range(5):
        batch = _mk(T0 + timedelta(minutes=i), LOSSY)
        with session_scope(factory) as session:
            IngestionService(session).ingest_batch(batch)
            enqueue_discrepancy_job(session, batch.batch_id, PIPELINE_ID)

    # Simulate 20 concurrent workers trying to drain
    import threading
    results = []
    def worker():
        try:
            stats = drain_discrepancy_jobs(engine, limit=10)
            results.append(stats)
        except Exception:
            pass

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads: t.start()
    for t in threads: t.join()

    # Total claimed should be exactly 5
    total_claimed = sum(r["claimed"] for r in results)
    assert total_claimed == 5
    with session_scope(factory) as session:
        assert all(j.status == "completed" for j in DiscrepancyJobStore(session).list_jobs())
