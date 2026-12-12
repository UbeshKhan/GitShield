"""Subprocess worker for the CP-16.3 multi-process tests.

Run as a script from ``backend/``::

    python tests/logguard/multiworker_probe.py <db_path> <json_spec>

It builds its own engine and app on one SQLite file, ingests the batches in
``spec["posts"]`` through the real ``POST /telemetry/batches`` route, and prints
one JSON line with the HTTP status of each post. Several of these run at the
same time against the same file, which is the multi-worker case (separate
processes, separate in-memory trackers, real database transactions).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from uuid import uuid4


def _event(stamp: str) -> dict:
    return {
        "event_id": str(uuid4()),
        "stage": "collector",
        "timestamp": stamp,
        "payload": {"level": "INFO", "message": "probe"},
        "status": "processed",
        "error": None,
    }


def main() -> int:
    db_path = sys.argv[1]
    spec = json.loads(sys.argv[2])

    os.environ["API_AUTH_KEY"] = spec.get("api_key", "")
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ["LOGGUARD_DATABASE_URL"] = f"sqlite:///{db_path}"
    for name, value in spec.get("env", {}).items():
        os.environ[name] = str(value)

    from app.logguard.config import get_settings

    get_settings.cache_clear()

    from app.logguard.main import create_app
    from app.logguard.storage.database import (
        init_db,
        make_engine,
        make_session_factory,
    )
    from app.logguard.storage.repository import StorageRepository
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

    engine = make_engine(f"sqlite:///{db_path}")
    init_db(engine)
    factory = make_session_factory(engine)
    with Session(engine, expire_on_commit=False) as session:
        StorageRepository(session).ensure_default_pipeline()
        session.commit()

    app = create_app()
    app.state.engine = engine
    app.state.session_factory = factory
    headers = {"X-API-KEY": spec.get("api_key", "")}

    statuses: list[int] = []
    with TestClient(app, raise_server_exceptions=False) as client:
        for post in spec["posts"]:
            stamp = datetime.fromisoformat(post["window_start"]).isoformat().replace(
                "+00:00", "Z"
            )
            payload = {
                "batch_id": post.get("batch_id") or str(uuid4()),
                "ingestion_time": stamp,
                "source": "collector-1",
                "source_id": post.get("source_id", "app-1"),
                "events": [_event(stamp)],
                "metadata": {
                    "stage_counts": post["counts"],
                    "window_start": stamp,
                    "window_end": stamp,
                },
            }
            response = client.post(
                "/api/v1/telemetry/batches", json=payload, headers=headers
            )
            statuses.append(response.status_code)

    print(json.dumps({"statuses": statuses}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
