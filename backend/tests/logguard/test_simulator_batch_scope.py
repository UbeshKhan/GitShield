"""CP-6 regression tests: batch-scoped event IDs & consecutive simulation runs."""
import pytest
from uuid import uuid4
from app.logguard.ingestion.scenarios import SCENARIOS
from app.logguard.ingestion.simulator import generate_batch
from app.logguard.ingestion.ingestion import IngestionService
from app.logguard.storage.database import make_engine, make_session_factory, init_db, session_scope

def test_same_batch_id_same_scenario_produces_identical_event_ids():
    scenario, _ = SCENARIOS["normal_baseline"]
    bid = uuid4()
    b1 = generate_batch(scenario, batch_id=bid)
    b2 = generate_batch(scenario, batch_id=bid)
    assert [e.event_id for e in b1.events] == [e.event_id for e in b2.events]

def test_different_batch_ids_produce_different_event_ids():
    scenario, _ = SCENARIOS["normal_baseline"]
    b1 = generate_batch(scenario, batch_id=uuid4())
    b2 = generate_batch(scenario, batch_id=uuid4())
    assert [e.event_id for e in b1.events] != [e.event_id for e in b2.events]

def test_event_ids_unique_within_batch():
    for name, (scenario, _) in SCENARIOS.items():
        batch = generate_batch(scenario)
        event_ids = [e.event_id for e in batch.events]
        assert len(event_ids) == len(set(event_ids)), f"Duplicate event IDs within batch for scenario {name}"

def test_five_consecutive_runs_normal_baseline(tmp_path):
    db_path = tmp_path / "test.db"
    engine = make_engine(f"sqlite:///{db_path}")
    init_db(engine)
    factory = make_session_factory(engine)

    scenario, _ = SCENARIOS["normal_baseline"]

    for i in range(5):
        with session_scope(factory) as session:
            service = IngestionService(session)
            batch = generate_batch(scenario)
            count = service.ingest_batch(batch)
            assert count == 4000

def test_repeated_runs_collector_loss(tmp_path):
    db_path = tmp_path / "test.db"
    engine = make_engine(f"sqlite:///{db_path}")
    init_db(engine)
    factory = make_session_factory(engine)

    scenario, _ = SCENARIOS["collector_loss"]

    for i in range(5):
        with session_scope(factory) as session:
            service = IngestionService(session)
            batch = generate_batch(scenario)
            count = service.ingest_batch(batch)
            assert count == 3600
