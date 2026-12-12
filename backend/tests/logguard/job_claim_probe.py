import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.logguard.detection.discrepancy.jobs import DiscrepancyJobStore
from app.logguard.storage.database import make_engine, make_session_factory, session_scope


def main():
    cmd = sys.argv[1]
    db = sys.argv[2]
    pipeline_id = sys.argv[3]
    worker = sys.argv[4]
    engine = make_engine(f"sqlite:///{db}")
    factory = make_session_factory(engine)

    if cmd == "claim":
        with session_scope(factory) as session:
            job = DiscrepancyJobStore(session).claim_next(
                worker_id=worker, lease_seconds=float(sys.argv[5])
            )
            if job is None:
                print(json.dumps({"worker": worker, "claimed": None}))
            else:
                print(json.dumps({
                    "worker": worker,
                    "claimed": {
                        "id": job.id,
                        "attempts": job.attempts,
                        "batch_id": job.batch_id,
                        "max_attempts": job.max_attempts,
                    },
                }))
        return

    if cmd == "complete":
        job_id = sys.argv[5]
        with session_scope(factory) as session:
            store = DiscrepancyJobStore(session)
            before = store.get(job_id)
            before_status = before.status if before else None
            before_owner = before.claimed_by if before else None
            store.mark_completed(job_id, worker_id=worker)
            after = store.get(job_id)
        result = "completed" if (
            after and after.status == "completed"
            and before_status == "processing" and before_owner == worker
        ) else "ignored"
        print(json.dumps({"worker": worker, "result": result, "job_status": after.status if after else None}))
        return

    if cmd == "fail":
        job_id = sys.argv[5]
        with session_scope(factory) as session:
            store = DiscrepancyJobStore(session)
            before = store.get(job_id)
            before_status = before.status if before else None
            before_owner = before.claimed_by if before else None
            before_attempts = before.attempts if before else None
            store.mark_retry(job_id, error="boom", delay_seconds=0, worker_id=worker)
            after = store.get(job_id)
        changed = bool(after and (
            after.status != before_status
            or after.claimed_by != before_owner
            or after.attempts != before_attempts
        ))
        result = "changed" if changed else "ignored"
        print(json.dumps({"worker": worker, "result": result, "job_status": after.status if after else None}))
        return

    if cmd == "drain-crash-after-apply":
        # Simulate crash after CP-15 state application commits but before job completion commits.
        import os as _os
        import app.logguard.detection.discrepancy.jobs as jobs_mod
        import app.logguard.detection.pipeline_discrepancies as pd_mod

        def boom(self, job_id, *, worker_id=None, now=None):
            _os._exit(99)

        jobs_mod.DiscrepancyJobStore.mark_completed = boom
        pd_mod.DiscrepancyJobStore.mark_completed = boom
        from app.logguard.detection.pipeline_discrepancies import drain_discrepancy_jobs
        drain_discrepancy_jobs(engine, limit=1)
        print(json.dumps({"worker": worker, "result": "drained"}))
        return

    if cmd == "drain":
        from app.logguard.detection.pipeline_discrepancies import drain_discrepancy_jobs
        stats = drain_discrepancy_jobs(engine, limit=int(sys.argv[5]) if len(sys.argv) > 5 else 10)
        print(json.dumps({"worker": worker, "result": stats}))
        return

    print(json.dumps({"error": "unknown", "cmd": cmd}))


if __name__ == "__main__":
    main()
