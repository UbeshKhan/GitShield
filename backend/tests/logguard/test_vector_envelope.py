"""Vector integration envelope validation (no Docker required).

Replays the exact semantics of deployment/vector/vector.toml in Python:
  file lines -> parse_json (abort on malformed) -> to_event normalize
  (abort on missing/unparseable timestamp) -> reduce batch -> envelope.

Asserts:
  - the produced envelope validates against the frozen TelemetryBatch model;
  - parsed JSONL fields are preserved (no silent defaulting);
  - malformed lines are rejected, never turned into valid-looking events;
  - a multi-event batch persists through the real ingestion service and
    reaches the detection engine (collector_loss scenario shape);
  - static config invariants (checkpoints on, data_dir, batching, mounts).
"""
from __future__ import annotations

import json
import tomllib
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.logguard.detection.engine import detect
from app.logguard.detection.thresholds import DetectionThresholds
from app.logguard.ingestion.ingestion import IngestionService
from app.logguard.ingestion.normalizer import normalize_batch
from app.logguard.models.telemetry import TelemetryBatch
from app.logguard.storage.database import init_db, make_engine, make_session_factory, session_scope
from app.logguard.storage.repository import StorageRepository

ROOT = Path(__file__).resolve().parents[3]  # GitShield repo root
VECTOR_TOML = ROOT / "deployment" / "vector" / "vector.toml"
COMPOSE = ROOT / "deployment" / "vector" / "docker-compose.yml"
SAMPLE_LOG = ROOT / "deployment" / "vector" / "app.log"


def _load_toml() -> dict:
    return tomllib.loads(VECTOR_TOML.read_text(encoding="utf-8"))


def _parse_line(line: str) -> dict | None:
    """Mirror transforms.parse_logs: malformed JSON -> abort (None)."""
    try:
        parsed = json.loads(line)
    except (json.JSONDecodeError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _to_event(parsed: dict) -> dict | None:
    """Mirror transforms.to_event: missing/bad timestamp -> abort (None)."""
    ts_raw = parsed.get("timestamp")
    if ts_raw is None:
        return None
    try:
        ts = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return {
        "event_id": str(uuid.uuid4()),
        "stage": parsed.get("stage") or "collector",
        "status": "received",
        "timestamp": ts.isoformat().replace("+00:00", "Z"),
        "payload": {
            "level": parsed.get("level") or "INFO",
            "message": parsed.get("message") or "",
            "request_id": parsed.get("request_id"),
            "count": parsed.get("count"),
            "reason": parsed.get("reason"),
        },
    }


def _envelope(events: list[dict]) -> dict:
    """Mirror transforms.to_batch + the reduce batching step."""
    return {
        "batch_id": str(uuid.uuid4()),
        "ingestion_time": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source": "vector",
        "source_id": "collector-001",
        "events": events,
        "metadata": {"vector_version": "0.38.0", "batch_size": len(events)},
    }


def _lines_to_events(lines: list[str]) -> tuple[list[dict], int]:
    events: list[dict] = []
    dropped = 0
    for line in lines:
        if not line.strip():
            continue
        parsed = _parse_line(line)
        if parsed is None:
            dropped += 1
            continue
        event = _to_event(parsed)
        if event is None:
            dropped += 1
            continue
        events.append(event)
    return events, dropped


# --------------------------------------------------------------------------
# Static config invariants
# --------------------------------------------------------------------------

def test_vector_config_checkpoints_and_datadir():
    cfg = _load_toml()
    assert cfg["data_dir"] == "/var/lib/vector"
    source = cfg["sources"]["app_logs"]
    assert source["ignore_checkpoints"] is False
    assert "/var/log/logguard-sample/app.log" in source["include"]
    assert "/var/log/logguard/app.log" in source["include"]


def test_vector_config_batching_topology():
    cfg = _load_toml()
    reduce_cfg = cfg["transforms"]["batch_events"]
    assert reduce_cfg["type"] == "reduce"
    # The to_event transform wraps each event as {"batch_event": event};
    # the reduce merge collects those into an array (verified against the
    # real Vector 0.38.0 binary — see deployment/vector/vector.toml).
    assert reduce_cfg["merge_strategies"]["batch_event"] == "array"
    assert reduce_cfg["max_events"] >= 100  # >= MIN_VOLUME_THRESHOLD
    sink = cfg["sinks"]["logguard_api"]
    # Envelope already batched: sink must send one envelope per request.
    assert sink["batch"]["max_events"] == 1
    assert sink["uri"].endswith("/api/v1/telemetry/batches")


def test_compose_mounts_sample_and_persistent_datadir():
    text = COMPOSE.read_text(encoding="utf-8")
    assert "./app.log:/var/log/logguard-sample/app.log:ro" in text
    assert "vector-data:/var/lib/vector" in text


# --------------------------------------------------------------------------
# Envelope structure from the real sample log
# --------------------------------------------------------------------------

def test_sample_log_produces_valid_frozen_envelope():
    lines = SAMPLE_LOG.read_text(encoding="utf-8").splitlines()
    events, dropped = _lines_to_events(lines)
    # The sample file's 10-line `#` comment header is not JSONL: Vector
    # would attempt to parse each header line and drop it as malformed.
    # The 10 actual JSONL log lines must all survive.
    assert len(events) == 10
    assert dropped == 10

    envelope = _envelope(events)
    batch = TelemetryBatch.model_validate(envelope)
    assert batch.source == "vector"
    assert len(batch.events) == 10
    assert envelope["metadata"]["batch_size"] == 10

    # Parsed JSONL fields preserved verbatim (no silent defaulting).
    first = events[0]
    assert first["payload"]["message"] == "request handled"
    assert first["payload"]["request_id"] == "req-001"
    assert first["stage"] == "collector"
    assert first["status"] == "received"
    assert events[3]["stage"] == "transmitter"
    assert events[8]["payload"]["level"] == "ERROR"


def test_malformed_lines_are_rejected_not_validated():
    lines = [
        '{"timestamp":"2026-12-11T12:00:00Z","level":"INFO","message":"ok"}',
        "this is not json at all",
        '{"timestamp":"2026-12-11T12:00:01Z","level":"ERROR","message":"bad"}',
        '{"level":"INFO","message":"no timestamp"}',
        '{"timestamp":"not-a-date","level":"INFO","message":"bad ts"}',
        "[1,2,3]",
    ]
    events, dropped = _lines_to_events(lines)
    assert len(events) == 2
    assert dropped == 4
    # Survivors still form a valid frozen envelope.
    TelemetryBatch.model_validate(_envelope(events))


# --------------------------------------------------------------------------
# Multi-event batch reaches ingestion + detection (Phase 4 shape)
# --------------------------------------------------------------------------

def _synthetic_collector_loss_lines(total: int = 1000, lost: int = 100) -> list[str]:
    """1000 expected events, 100 lost before collector (S1 shape)."""
    lines = []
    kept = 0
    for i in range(total):
        if i < lost:
            continue  # dropped at source: never written to the log file
        kept += 1
        lines.append(json.dumps({
            "timestamp": "2026-12-11T12:00:00Z",
            "level": "INFO",
            "message": "request handled",
            "request_id": f"req-{i:04d}",
            "stage": "collector",
            "count": 1,
        }))
    return lines


def test_vector_shaped_batch_persists_and_detects(tmp_path):
    lines = _synthetic_collector_loss_lines()
    events, dropped = _lines_to_events(lines)
    assert dropped == 0
    assert len(events) == 900

    envelope = _envelope(events)
    envelope["metadata"]["generated"] = 1000  # expected entering pipeline
    batch = normalize_batch(envelope)

    engine = make_engine(f"sqlite:///{tmp_path / 'vector.db'}")
    init_db(engine)
    factory = make_session_factory(engine)
    with session_scope(factory) as session:
        count = IngestionService(session).ingest_batch(batch)
        assert count == 900

        repo = StorageRepository(session)
        pipeline_id = uuid.UUID(repo.ensure_default_pipeline().id)
        result = detect(batch, pipeline_id, DetectionThresholds())
    types = [e.type for inc in result.incidents for e in inc.evidence]
    assert "collection_loss" in types
    priorities = {inc.priority for inc in result.incidents}
    assert "critical" in priorities  # 10% unexplained loss >= 10% -> critical
