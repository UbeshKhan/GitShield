"""Simulator tests (Person 1): canonical scenarios vs matrix §3 counts.

Each scenario must generate a batch whose `metadata.stage_counts` match the
frozen expected counts exactly, with deterministic event IDs/timestamps.
"""
from __future__ import annotations

import pytest

from app.logguard.ingestion.scenarios import SCENARIOS
from app.logguard.ingestion.simulator import generate_batch


@pytest.mark.parametrize("name", sorted(SCENARIOS.keys()))
def test_scenario_stage_counts_match_matrix(name):
    scenario, expected = SCENARIOS[name]
    batch = generate_batch(scenario)
    assert batch.metadata["stage_counts"] == expected, name


@pytest.mark.parametrize("name", sorted(SCENARIOS.keys()))
def test_scenario_events_match_stage_counts(name):
    scenario, expected = SCENARIOS[name]
    batch = generate_batch(scenario)
    from collections import Counter

    per_stage = Counter(e.stage for e in batch.events if e.status == "processed")
    assert per_stage["collector"] == expected["collected"]
    assert per_stage["transmitter"] == expected["transmitted"]
    assert per_stage["processor"] == expected["processed"]
    assert per_stage["storage"] == expected["stored"]


def test_deterministic_event_ids_and_timestamps():
    scenario, _ = SCENARIOS["collector_loss"]
    from uuid import uuid4
    fixed_bid = uuid4()
    first = generate_batch(scenario, batch_id=fixed_bid)
    second = generate_batch(scenario, batch_id=fixed_bid)
    assert [e.event_id for e in first.events] == [e.event_id for e in second.events]
    assert [e.timestamp for e in first.events] == [e.timestamp for e in second.events]


def test_batch_scoped_event_ids():
    scenario, _ = SCENARIOS["normal_baseline"]
    from uuid import uuid4
    b1 = generate_batch(scenario, batch_id=uuid4())
    b2 = generate_batch(scenario, batch_id=uuid4())
    # Event IDs must be different across different batch IDs
    assert [e.event_id for e in b1.events] != [e.event_id for e in b2.events]
    # Event IDs must be unique within a single batch
    assert len(set(e.event_id for e in b1.events)) == len(b1.events)


def test_s2_filtered_events_emitted():
    scenario, expected = SCENARIOS["intentional_filtering"]
    batch = generate_batch(scenario)
    filtered = [e for e in batch.events if e.status == "filtered"]
    assert len(filtered) == expected["filtered"] == 150
    assert all(e.stage == "processor" for e in filtered)


def test_s4_dead_letter_events_emitted():
    scenario, expected = SCENARIOS["dead_letter_queue"]
    batch = generate_batch(scenario)
    dlq = [e for e in batch.events if e.status == "dead_letter"]
    assert len(dlq) == expected["dead_letter"] == 50
    assert all(e.error == "schema_validation_failed" for e in dlq)


def test_s3_delay_metadata_and_storage_timestamps():
    scenario, _ = SCENARIOS["processing_delay"]
    batch = generate_batch(scenario)
    assert batch.metadata["observed_delay_ms"] == 300
    storage_events = [e for e in batch.events if e.stage == "storage"]
    assert storage_events[0].timestamp.microsecond >= 300_000


def test_s6_counter_reset_metadata():
    scenario, _ = SCENARIOS["counter_reset"]
    batch = generate_batch(scenario)
    assert batch.metadata["counters"] == {"collector": {"previous": 1000, "current": 0}}


def test_s7_out_of_order_pair():
    scenario, _ = SCENARIOS["out_of_order"]
    batch = generate_batch(scenario)
    proc = [e for e in batch.events if e.stage == "processor"]
    assert proc[1].timestamp < proc[0].timestamp


def test_s5_duplicate_events_present():
    scenario, expected = SCENARIOS["duplicate_inflation"]
    batch = generate_batch(scenario)
    transmitted = [e for e in batch.events if e.stage == "transmitter"]
    assert len(transmitted) == expected["transmitted"] == 1070


def test_p1_pending_metadata():
    scenario, expected = SCENARIOS["pending_inflight"]
    batch = generate_batch(scenario)
    assert batch.metadata["stage_counts"]["pending"] == 300
    assert batch.metadata["stage_counts"]["stored"] == 700
