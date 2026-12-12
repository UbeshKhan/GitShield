"""Storage + ingestion tests (Person 1).

Verifies the blueprint §3 schema round-trips through the repository, the
normalizer derives authoritative stage_counts (matrix §2.5), and duplicate
batch ingestion is rejected (matrix A13).
"""
from __future__ import annotations

import uuid

import pytest

from app.logguard.ingestion.ingestion import DuplicateBatchError, IngestionService
from app.logguard.ingestion.normalizer import NormalizationError, normalize_batch
from app.logguard.storage.database import init_db, make_engine, make_session_factory, session_scope
from app.logguard.storage.repository import StorageRepository


@pytest.fixture()
def factory(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'storage.db'}")
    init_db(engine)
    return make_session_factory(engine)


def _event(stage="collector", status="processed", ts="2026-12-11T18:00:00.000Z"):
    return {
        "event_id": str(uuid.uuid4()),
        "stage": stage,
        "timestamp": ts,
        "payload": {"level": "INFO", "message": "ok"},
        "status": status,
        "error": None,
    }


def _batch(events=None, batch_id=None, **extra):
    payload = {
        "batch_id": batch_id or str(uuid.uuid4()),
        "ingestion_time": "2026-12-11T18:00:00.000Z",
        "source": "simulator",
        "source_id": "test-001",
        "events": events if events is not None else [_event()],
    }
    payload.update(extra)
    return payload


def test_ingest_persists_batch_and_events(factory):
    with session_scope(factory) as session:
        service = IngestionService(session)
        batch_id, count = service.ingest_raw(_batch())
        assert count == 1
        repo = StorageRepository(session)
        assert repo.batch_exists(batch_id)
        counts = repo.count_events_by_stage(batch_id)
        assert counts == {"collector": 1}


def test_duplicate_batch_rejected(factory):
    with session_scope(factory) as session:
        service = IngestionService(session)
        batch_id = uuid.uuid4()
        service.ingest_raw(_batch(batch_id=str(batch_id)))
        with pytest.raises(DuplicateBatchError):
            service.ingest_raw(_batch(batch_id=str(batch_id)))


def test_normalizer_derives_stage_counts(factory):
    events = [
        _event(stage="collector"),
        _event(stage="collector"),
        _event(stage="transmitter"),
        _event(stage="processor", status="filtered"),
        _event(stage="processor", status="dead_letter"),
    ]
    batch = normalize_batch(_batch(events=events))
    counts = batch.metadata["stage_counts"]
    assert counts["generated"] == 2
    assert counts["collected"] == 2
    assert counts["transmitted"] == 1
    assert counts["processed"] == 2
    assert counts["filtered"] == 1
    assert counts["dead_letter"] == 1
    assert counts["pending"] == 0


def test_normalizer_preserves_fixture_stage_counts():
    fixture_counts = {
        "generated": 1000,
        "collected": 900,
        "transmitted": 900,
        "processed": 900,
        "stored": 900,
        "filtered": 0,
        "dead_letter": 0,
        "pending": 0,
    }
    batch = normalize_batch(
        _batch(metadata={"stage_counts": fixture_counts})
    )
    assert batch.metadata["stage_counts"] == fixture_counts


def test_normalizer_rejects_pending_status():
    with pytest.raises(NormalizationError):
        normalize_batch(_batch(events=[_event(status="pending")]))


def test_default_pipeline_seeded(factory):
    with session_scope(factory) as session:
        repo = StorageRepository(session)
        row = repo.ensure_default_pipeline()
        assert [s.name for s in row.stages] == [
            "collector",
            "transmitter",
            "processor",
            "storage",
        ]
        # Idempotent: second call returns the same row.
        again = repo.ensure_default_pipeline()
        assert again.id == row.id
