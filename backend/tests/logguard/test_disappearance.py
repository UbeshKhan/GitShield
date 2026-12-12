"""Tests for log disappearance detection (CP-14)."""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.logguard.detection.disappearance import evaluate_source_disappearance
from app.logguard.detection.thresholds import DetectionThresholds
from app.logguard.models.telemetry import TelemetryBatch, TelemetryEvent
from app.logguard.storage.database import (
    init_db,
    make_engine,
    make_session_factory,
    session_scope,
)
from app.logguard.storage.repository import StorageRepository


@pytest.fixture()
def factory(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'disappearance.db'}")
    init_db(engine)
    return make_session_factory(engine)


def _make_batch(source_id="src-1", source_name="prod-collector", count=10, ts=None):
    if ts is None:
        ts = datetime.now(UTC)
    b_id = uuid4()
    events = [
        TelemetryEvent(
            event_id=uuid4(),
            stage="collector",
            timestamp=ts,
            payload={"msg": "ok"},
            status="processed",
        )
        for _ in range(count)
    ]
    return TelemetryBatch(
        batch_id=b_id,
        ingestion_time=ts,
        source=source_name,
        source_id=source_id,
        events=events,
        metadata={"stage_counts": {"generated": count, "collected": count}},
    )


def _volume_thresholds() -> DetectionThresholds:
    return DetectionThresholds(
        baseline_window_minutes=60.0,
        recent_window_minutes=10.0,
        volume_drop_threshold_pct=0.5,
        min_baseline_events=20,
        intermittent_min_gaps=99,  # isolate the volume-drop rule
    )


def test_disappearance_silence_detection(factory):
    th = DetectionThresholds(silence_threshold_minutes=5.0)
    t0 = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)
    t1 = t0 + timedelta(minutes=20)  # 20 min silence (> 5m threshold)

    with session_scope(factory) as session:
        repo = StorageRepository(session)
        repo.ensure_default_pipeline()
        pipe_id = uuid4()

        repo.save_batch(_make_batch(source_id="src-silence", ts=t0))
        b1 = _make_batch(source_id="src-silence", ts=t1)
        repo.save_batch(b1)

        incidents = evaluate_source_disappearance(session, b1, pipe_id, th)
        assert len(incidents) == 1
        assert incidents[0].evidence[0].type == "source_silence"
        assert incidents[0].priority == "high"


def test_disappearance_recovery(factory):
    th = DetectionThresholds(silence_threshold_minutes=5.0)
    t0 = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)
    t1 = t0 + timedelta(minutes=20)
    t2 = t1 + timedelta(minutes=2)  # Normal resume after outage

    with session_scope(factory) as session:
        repo = StorageRepository(session)
        pipe_id = uuid4()

        repo.save_batch(_make_batch(source_id="src-rec", ts=t0))
        b1 = _make_batch(source_id="src-rec", ts=t1)
        repo.save_batch(b1)

        # Trigger silence incident
        incidents1 = evaluate_source_disappearance(session, b1, pipe_id, th)
        assert len(incidents1) == 1
        assert incidents1[0].status == "open"

        # Now send next batch (recovery)
        b2 = _make_batch(source_id="src-rec", ts=t2)
        repo.save_batch(b2)

        evaluate_source_disappearance(session, b2, pipe_id, th)

        # Check that the open incident was closed
        from app.logguard.storage.models import IncidentRow

        row = session.query(IncidentRow).filter_by(id=incidents1[0].id.hex).first()
        assert row is not None
        assert row.status == "closed"


def test_disappearance_volume_drop(factory):
    th = _volume_thresholds()
    t_base = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)

    with session_scope(factory) as session:
        repo = StorageRepository(session)
        pipe_id = uuid4()

        # Baseline: 5 batches with 100 events each in baseline window
        for i in range(5):
            ts = t_base + timedelta(minutes=i * 5)
            repo.save_batch(_make_batch(source_id="src-drop", count=100, ts=ts))

        # Recent: 2 batches with 10 events each (< 50% of baseline)
        repo.save_batch(
            _make_batch(source_id="src-drop", count=10, ts=t_base + timedelta(minutes=52))
        )
        b_rec2 = _make_batch(
            source_id="src-drop", count=10, ts=t_base + timedelta(minutes=55)
        )
        repo.save_batch(b_rec2)

        incidents = evaluate_source_disappearance(session, b_rec2, pipe_id, th)
        assert len(incidents) == 1
        assert incidents[0].evidence[0].type == "volume_drop"
        assert incidents[0].priority == "medium"


def test_disappearance_volume_drop_stays_open_while_volume_is_low(factory):
    th = _volume_thresholds()
    t_base = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)

    with session_scope(factory) as session:
        repo = StorageRepository(session)
        pipe_id = uuid4()

        for i in range(5):
            repo.save_batch(
                _make_batch(source_id="src-low", count=100, ts=t_base + timedelta(minutes=i * 5))
            )

        repo.save_batch(
            _make_batch(source_id="src-low", count=10, ts=t_base + timedelta(minutes=52))
        )
        b2 = _make_batch(source_id="src-low", count=10, ts=t_base + timedelta(minutes=55))
        repo.save_batch(b2)

        created = evaluate_source_disappearance(session, b2, pipe_id, th)
        assert len(created) == 1
        incident_id = created[0].id.hex

        # Next batch still delivers a low volume: the incident must stay open.
        b3 = _make_batch(source_id="src-low", count=10, ts=t_base + timedelta(minutes=56))
        repo.save_batch(b3)
        again = evaluate_source_disappearance(session, b3, pipe_id, th)

        from app.logguard.storage.models import IncidentRow

        assert again == []
        assert session.query(IncidentRow).filter_by(id=incident_id).first().status == "open"


def test_disappearance_volume_drop_recovers_when_volume_returns(factory):
    th = _volume_thresholds()
    t_base = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)

    with session_scope(factory) as session:
        repo = StorageRepository(session)
        pipe_id = uuid4()

        for i in range(5):
            repo.save_batch(
                _make_batch(source_id="src-heal", count=100, ts=t_base + timedelta(minutes=i * 5))
            )

        for offset, count in ((52, 10), (55, 10)):
            repo.save_batch(
                _make_batch(
                    source_id="src-heal", count=count, ts=t_base + timedelta(minutes=offset)
                )
            )

        created = evaluate_source_disappearance(
            session,
            _make_batch(source_id="src-heal", count=10, ts=t_base + timedelta(minutes=55)),
            pipe_id,
            th,
        )
        assert len(created) == 1
        incident_id = created[0].id.hex

        for offset in (56, 57, 58):
            batch = _make_batch(
                source_id="src-heal", count=100, ts=t_base + timedelta(minutes=offset)
            )
            repo.save_batch(batch)
            evaluate_source_disappearance(session, batch, pipe_id, th)

        from app.logguard.storage.models import DetectionEvidenceRow, IncidentRow

        row = session.query(IncidentRow).filter_by(id=incident_id).first()
        assert row.status == "closed"
        types = [
            e.type
            for e in session.query(DetectionEvidenceRow).filter_by(incident_id=incident_id)
        ]
        assert "source_recovery" in types


def test_disappearance_intermittent_delivery(factory):
    th = DetectionThresholds(
        silence_threshold_minutes=15.0,
        intermittent_min_gaps=3,
        intermittent_min_gap_minutes=2.0,
        baseline_window_minutes=60.0,
        recent_window_minutes=10.0,
    )
    t_base = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)

    with session_scope(factory) as session:
        repo = StorageRepository(session)
        pipe_id = uuid4()

        # Four batches, 5-minute gaps: irregular but never silent.
        created = []
        for i in range(4):
            batch = _make_batch(
                source_id="src-flaky", count=10, ts=t_base + timedelta(minutes=i * 5)
            )
            repo.save_batch(batch)
            created = evaluate_source_disappearance(session, batch, pipe_id, th)

        assert len(created) == 1
        assert created[0].evidence[0].type == "intermittent_delivery"
        assert created[0].priority == "medium"
        incident_id = created[0].id.hex

        # A fifth irregular gap must not open a second incident.
        batch = _make_batch(
            source_id="src-flaky", count=10, ts=t_base + timedelta(minutes=20)
        )
        repo.save_batch(batch)
        assert evaluate_source_disappearance(session, batch, pipe_id, th) == []

        from app.logguard.storage.models import IncidentRow

        assert session.query(IncidentRow).filter_by(id=incident_id).count() == 1
