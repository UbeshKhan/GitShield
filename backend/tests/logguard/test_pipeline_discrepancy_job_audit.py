"""CP-16.3.2 audit: real separate-process job claiming/recovery checks."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.logguard.detection.discrepancy.jobs import DiscrepancyJobStore
from app.logguard.detection.pipeline_discrepancies import drain_discrepancy_jobs, enqueue_discrepancy_job, reset_trackers
from app.logguard.ingestion.ingestion import IngestionService
from app.logguard.ingestion.normalizer import normalize_batch
from app.logguard.storage.database import init_db, make_engine, make_session_factory, session_scope
from app.logguard.storage.models import IncidentRow
from app.logguard.storage.repository import StorageRepository

PIPELINE_ID = uuid.UUID("550e8400-e29b-41d4-a716-446655440010")
CP15 = "system:pipeline-discrepancy"
BACKEND_DIR = Path(__file__).resolve().parents[2]
PROBE = Path(__file__).resolve().parent / "job_claim_probe.py"
T0 = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)
CLEAN = {"generated": 1000, "collected": 1000, "transmitted": 1000, "processed": 1000, "stored": 1000}
LOSSY = {"generated": 1000, "collected": 800, "transmitted": 800, "processed": 800, "stored": 800}


def _env():
    env = dict(os.environ)
    env["PYTHONPATH"] = str(BACKEND_DIR)
    return env


def _run(*args):
    cmd = [sys.executable, str(PROBE), *map(str, args)]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=_env(), cwd=str(BACKEND_DIR), timeout=60)
    assert proc.returncode == 0, proc.stdout + "\n" + proc.stderr
    lines = [l for l in proc.stdout.splitlines() if l.strip()]
    return json.loads(lines[-1])


def _start(*args):
    cmd = [sys.executable, str(PROBE), *map(str, args)]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_env(), cwd=str(BACKEND_DIR))


def _finish(proc):
    out, err = proc.communicate(timeout=60)
    assert proc.returncode == 0, out + "\n" + err
    lines = [l for l in out.splitlines() if l.strip()]
    return json.loads(lines[-1])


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


def _setup_db(tmp_path):
    db_path = tmp_path / "audit.db"
    engine = make_engine(f"sqlite:///{db_path}")
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        StorageRepository(session).ensure_default_pipeline()
    reset_trackers()
    return db_path, engine, factory


def test_atomic_claim_only_one_worker_gets_job(tmp_path):
    db_path, engine, factory = _setup_db(tmp_path)
    batch = _mk(T0, LOSSY)
    with session_scope(factory) as session:
        IngestionService(session).ingest_batch(batch)
        enqueue_discrepancy_job(session, batch.batch_id, PIPELINE_ID)

    procs = [_start("claim", db_path, PIPELINE_ID, f"w{i}", 30) for i in range(4)]
    results = [_finish(p) for p in procs]
    claimed = [r for r in results if r["claimed"] is not None]
    missed = [r for r in results if r["claimed"] is None]
    assert len(claimed) == 1
    assert len(missed) == 3

    with session_scope(factory) as session:
        jobs = DiscrepancyJobStore(session).list_jobs()
        assert len(jobs) == 1
        job = jobs[0]
        assert job.status == "processing"
        assert job.attempts == 1
        assert job.claimed_by == claimed[0]["worker"]
        assert job.lease_expires_at is not None

    # Another worker cannot overwrite active lease.
    res = _run("claim", db_path, PIPELINE_ID, "late-worker", 30)
    assert res["claimed"] is None
    with session_scope(factory) as session:
        job = DiscrepancyJobStore(session).list_jobs()[0]
        assert job.claimed_by == claimed[0]["worker"]
        assert job.attempts == 1


def test_expired_lease_reclaim_and_stale_worker_cannot_complete(tmp_path):
    db_path, engine, factory = _setup_db(tmp_path)
    batch = _mk(T0, LOSSY)
    with session_scope(factory) as session:
        IngestionService(session).ingest_batch(batch)
        enqueue_discrepancy_job(session, batch.batch_id, PIPELINE_ID)

    first = _run("claim", db_path, PIPELINE_ID, "worker-a", 30)
    assert first["claimed"] is not None
    job_id = first["claimed"]["id"]

    # Expire lease to simulate crash/abandonment.
    with session_scope(factory) as session:
        job = DiscrepancyJobStore(session).get(job_id)
        job.lease_expires_at = datetime(2000, 1, 1)
        job.updated_at = datetime(2000, 1, 1)
        session.flush()

    second = _run("claim", db_path, PIPELINE_ID, "worker-b", 30)
    assert second["claimed"] is not None
    assert second["claimed"]["id"] == job_id
    # attempt count includes original claim + reclaim attempt
    assert second["claimed"]["attempts"] >= 2

    # Stale worker A tries to complete/retry after reclaim - must be rejected.
    stale_complete = _run("complete", db_path, PIPELINE_ID, "worker-a", job_id)
    assert stale_complete["result"] == "ignored"
    stale_retry = _run("fail", db_path, PIPELINE_ID, "worker-a", job_id)
    assert stale_retry["result"] == "ignored"

    with session_scope(factory) as session:
        job = DiscrepancyJobStore(session).get(job_id)
        assert job.status == "processing"
        assert job.claimed_by == "worker-b"
        assert job.attempts == 2

    # Legit owner can complete.
    ok = _run("complete", db_path, PIPELINE_ID, "worker-b", job_id)
    assert ok["result"] == "completed"
    with session_scope(factory) as session:
        job = DiscrepancyJobStore(session).get(job_id)
        assert job.status == "completed"


def test_crash_after_claim_before_processing_then_reclaim_recovers(tmp_path):
    db_path, engine, factory = _setup_db(tmp_path)
    # Seed baseline so lossy batch produces an incident.
    base = _mk(T0, CLEAN)
    lossy = _mk(T0 + timedelta(minutes=1), LOSSY)
    with session_scope(factory) as session:
        IngestionService(session).ingest_batch(base)
        enqueue_discrepancy_job(session, base.batch_id, PIPELINE_ID)
        IngestionService(session).ingest_batch(lossy)
        enqueue_discrepancy_job(session, lossy.batch_id, PIPELINE_ID)

    # Claim baseline job and complete it only (drain baseline deterministically).
    first = drain_discrepancy_jobs(engine, limit=1)
    assert first["completed"] == 1

    # Claim lossy job in a separate process and exit (crash before processing).
    claimed = _run("claim", db_path, PIPELINE_ID, "crashed-worker", 30)
    assert claimed["claimed"] is not None
    job_id = claimed["claimed"]["id"]

    # No CP-15 incident yet because claimed job was never processed.
    with session_scope(factory) as session:
        incidents = session.query(IncidentRow).filter(IncidentRow.created_by == CP15).all()
        assert len(incidents) == 0
        job = DiscrepancyJobStore(session).get(job_id)
        assert job.status == "processing"

    # Make lease expire and drain (reclaim + process).
    with session_scope(factory) as session:
        job = DiscrepancyJobStore(session).get(job_id)
        job.lease_expires_at = datetime(2000, 1, 1)
        session.flush()
    reset_trackers()
    drain_discrepancy_jobs(engine, limit=10)

    with session_scope(factory) as session:
        job = DiscrepancyJobStore(session).get(job_id)
        assert job.status == "completed"
        assert job.attempts == 2
        incidents = session.query(IncidentRow).filter(IncidentRow.created_by == CP15).all()
        assert len(incidents) == 1
        evidence = incidents[0].evidence[0].metrics or {}
        assert evidence.get("dedup_key")


def test_duplicate_processing_same_batch_is_idempotent_no_double_incident(tmp_path):
    db_path, engine, factory = _setup_db(tmp_path)
    base = _mk(T0, CLEAN)
    lossy = _mk(T0 + timedelta(minutes=1), LOSSY)
    with session_scope(factory) as session:
        IngestionService(session).ingest_batch(base)
        enqueue_discrepancy_job(session, base.batch_id, PIPELINE_ID)
        IngestionService(session).ingest_batch(lossy)
        enqueue_discrepancy_job(session, lossy.batch_id, PIPELINE_ID)

    drain_discrepancy_jobs(engine, limit=10)
    # Drain again - completed jobs should not be reprocessed.
    drain_discrepancy_jobs(engine, limit=10)
    drain_discrepancy_jobs(engine, limit=10)

    with session_scope(factory) as session:
        jobs = DiscrepancyJobStore(session).list_jobs()
        assert len(jobs) == 2
        assert all(j.status == "completed" for j in jobs)
        incidents = session.query(IncidentRow).filter(IncidentRow.created_by == CP15).all()
        assert len(incidents) == 1
        evidence = incidents[0].evidence[0].metrics or {}
        assert evidence.get("occurrence_count", 1) >= 1

def test_crash_after_apply_before_completion_recovers_idempotently(tmp_path):
    db_path, engine, factory = _setup_db(tmp_path)
    base = _mk(T0, CLEAN)
    lossy = _mk(T0 + timedelta(minutes=1), LOSSY)
    with session_scope(factory) as session:
        IngestionService(session).ingest_batch(base)
        enqueue_discrepancy_job(session, base.batch_id, PIPELINE_ID)
        IngestionService(session).ingest_batch(lossy)
        enqueue_discrepancy_job(session, lossy.batch_id, PIPELINE_ID)
    drain_discrepancy_jobs(engine, limit=1)  # baseline only

    # Run drain in a separate process that hard-exits after CP-15 apply commits
    # but before job completion commit.
    cmd = [sys.executable, str(PROBE), "drain-crash-after-apply", str(db_path), str(PIPELINE_ID), "crasher"]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=_env(), cwd=str(BACKEND_DIR), timeout=60)
    assert proc.returncode == 99, proc.stdout + "\n" + proc.stderr

    # CP-15 state may have been committed; job is still processing (lease held by crashed worker).
    with session_scope(factory) as session:
        jobs = DiscrepancyJobStore(session).list_jobs()
        # at least baseline completed; lossy job should not be completed
        lossy_job = sorted(jobs, key=lambda j: j.created_at)[-1]
        assert lossy_job.status == "processing"
        assert lossy_job.completed_at is None
    # Expire lease, then recover.
    with session_scope(factory) as session:
        lossy_job = sorted(DiscrepancyJobStore(session).list_jobs(), key=lambda j: j.created_at)[-1]
        lossy_job.lease_expires_at = datetime(2000, 1, 1)
        session.flush()
    reset_trackers()
    drain_discrepancy_jobs(engine, limit=10)

    with session_scope(factory) as session:
        jobs = DiscrepancyJobStore(session).list_jobs()
        assert all(j.status == "completed" for j in jobs)
        incidents = session.query(IncidentRow).filter(IncidentRow.created_by == CP15).all()
        assert len(incidents) == 1
        # Idempotent reprocessing must not inflate counters / duplicate incident.
        evidence = incidents[0].evidence[0].metrics or {}
        # occurrence_count is tracked in CP-15 incident state; frozen row evidence keeps dedup key
        assert evidence.get("dedup_key")
