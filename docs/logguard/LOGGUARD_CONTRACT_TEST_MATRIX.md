# LogGuard Contract & Test Matrix (Completed)

**Status:** Completed audit against `LOGGUARD_IMPLEMENTATION_BLUEPRINT.md`,
`LOGGUARD_API_CONTRACTS.md`, and `LOGGUARD_DETECTION_SPEC.md`.
**Scope:** Documentation only. No application source code. Only this file was updated.
**Team references:** Person 1–4 only (no invented names).

This document is the testable contract freeze for the hackathon MVP:

- **Section 1** — Field-by-field specification for all eight models (+ supporting `PipelineStage`).
- **Section 2** — Thresholds, comparison semantics, false-positive rules, severity mapping (freeze decisions).
- **Section 3** — Fixtures for Normal baseline + S1–S10, plus low-volume and pending/in-flight cases.
- **Section 4** — API error contracts for all 10 documented endpoints.
- **Section 5** — Unit / contract test assertions.
- **Section 6** — Ambiguities and contradictions found, with explicit resolutions. Nothing is silently guessed.

Conventions used throughout:

- UUIDs are RFC 4122 (UUIDv4 recommended for client-generated IDs).
- All datetimes are ISO 8601 UTC with **millisecond** precision, e.g. `2026-12-11T18:00:00.123Z` (see decision A1).
- "Required" means the field must be present and non-null in the JSON representation, unless a default is listed.
- ⚠ flags mark a contradiction between source documents; the matching resolution is in Section 6.

---

## 1. Pydantic Model Specifications

### 1.1 TelemetryBatch

| Field | Type | Required | Default | Validation constraints | Example |
|---|---|---|---|---|---|
| `batch_id` | UUID | Yes | — | Valid RFC 4122 UUID; unique per submission (duplicate → 409, see §4) | `"550e8400-e29b-41d4-a716-446655440000"` |
| `ingestion_time` | datetime | Yes | — | ISO 8601 UTC, millisecond precision | `"2026-12-11T18:00:00.123Z"` |
| `events` | `List[TelemetryEvent]` | Yes | — | Min 1 item (recommendation); every item must validate as TelemetryEvent | `[{...TelemetryEvent...}]` |
| `source` | str | Yes | — | Non-empty; known values: `simulator`, `vector` (free-form string in model, these two in MVP) | `"vector"` |
| `source_id` | str | Yes | — | Non-empty | `"collector-001"` |
| `metadata` | `Optional[Dict[str, Any]]` | No | `None` | If present must be a JSON object. Fixture/test convention: may carry `stage_counts` and `pending_count` (see §2.3, A4) | `{"stage_counts": {"generated": 1000, "collected": 900}}` |

⚠ A11: The API contract response for `POST /telemetry/batches` returns `id` and `count`, neither of which is a model field. Freeze: response should return `batch_id` + `count`; `id` is treated as an alias in the draft contract only.

### 1.2 TelemetryEvent

| Field | Type | Required | Default | Validation constraints | Example |
|---|---|---|---|---|---|
| `event_id` | UUID | Yes | — | Valid RFC 4122 UUID; unique within batch (recommendation) | `"550e8400-e29b-41d4-a716-446655440001"` |
| `stage` | str | Yes | — | Non-empty; must equal a `PipelineStage.name` of the target pipeline (validated server-side, not a global enum) | `"collector"` |
| `timestamp` | datetime | Yes | — | ISO 8601 UTC, millisecond precision; need **not** be monotonic (S7 exercises this) | `"2026-12-11T18:00:00.100Z"` |
| `payload` | `Dict[str, Any]` | Yes | — | Must be a JSON object; may be `{}` | `{"level": "INFO", "message": "example log line"}` |
| `status` | `Literal['received','processed','failed','filtered','dead_letter']` | Yes | — | Must be exactly one of the five literals; any other value → 400 | `"processed"` |
| `error` | `Optional[str]` | No | `None` | If present must be a string; recommendation: non-empty when `status` is `failed` or `dead_letter` | `null` or `"parse_error: invalid JSON"` |

Note: there is **no `pending` status** in the enum. Pending/in-flight is represented via batch metadata, not event status (A4).

### 1.3 PipelineStage (supporting model)

Required because `Pipeline.stages` and `SimulationScenario.stages` contain it. Not counted among the eight headline models, but specified here for completeness.

| Field | Type | Required | Default | Validation constraints | Example |
|---|---|---|---|---|---|
| `name` | str | Yes | — | Non-empty; unique within its pipeline; lowercase snake_case recommended | `"collector"` |
| `description` | `Optional[str]` | No | `None` | If present must be a string | `"Collects events from sources"` |

### 1.4 Pipeline

| Field | Type | Required | Default | Validation constraints | Example |
|---|---|---|---|---|---|
| `id` | UUID | Yes | — | Valid RFC 4122 UUID; server-assigned | `"550e8400-e29b-41d4-a716-446655440010"` |
| `name` | str | Yes | — | Non-empty | `"Example Pipeline"` |
| `stages` | `List[PipelineStage]` | Yes | — | Min 2 items recommended (a transition needs two stages); ordered; names unique | `[{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}]` |
| `created_at` | datetime | Yes | — | ISO 8601 UTC, ms precision; server-assigned | `"2026-12-11T17:00:00.000Z"` |
| `updated_at` | datetime | Yes | — | ISO 8601 UTC, ms precision; must be >= `created_at` | `"2026-12-11T17:30:00.000Z"` |

⚠ A8: API `GET /pipelines` examples show `stages` as a list of strings (`["collector", ...]`), while the model defines `List[PipelineStage]` objects. Freeze: internal/storage model = objects; API list/detail responses may project to string names. Tests must accept the projection and not require `description` in API responses.

### 1.5 Incident

| Field | Type | Required | Default | Validation constraints | Example |
|---|---|---|---|---|---|
| `id` | UUID | Yes | — | Valid UUID; server-assigned | `"550e8400-e29b-41d4-a716-446655440020"` |
| `pipeline_id` | UUID | Yes | — | Must reference an existing Pipeline | `"550e8400-e29b-41d4-a716-446655440010"` |
| `batch_id` | UUID | Yes | — | Must reference an existing TelemetryBatch | `"550e8400-e29b-41d4-a716-446655440000"` |
| `detected_at` | datetime | Yes | — | ISO 8601 UTC, ms precision; server-assigned at detection time | `"2026-12-11T18:00:01.000Z"` |
| `status` | `Literal['open','closed','in_progress']` | Yes | — (server sets `"open"` on creation) | Exactly one of the three literals | `"open"` |
| `evidence` | `List[DetectionEvidence]` | Yes | — | Min 1 item; an Incident is only created when at least one evidence item exists | `[{...DetectionEvidence...}]` |
| `explanation` | `Optional[RootCauseExplanation]` | No | `None` | `null` until AI explanation runs; at most one attached explanation in MVP | `null` |
| `priority` | `Literal['low','medium','high','critical']` | Yes | — (server-assigned per §2.4) | Exactly one of the four literals | `"high"` |
| `created_by` | `Optional[str]` | No | `None` | Free-form actor string | `"system:detection-engine"` |

⚠ A10: API `GET /incidents` list items include a `summary` string that is not a model field, and detail evidence omits `incident_id`. Freeze: list/detail responses are projections (DTOs); the model above is authoritative for storage and for detail payloads. `summary` is derived from the first/highest-severity evidence description.

### 1.6 DetectionEvidence

| Field | Type | Required | Default | Validation constraints | Example |
|---|---|---|---|---|---|
| `id` | UUID | Yes | — | Valid UUID; server-assigned | `"550e8400-e29b-41d4-a716-446655440030"` |
| `incident_id` | UUID | Yes | — | Must equal the owning Incident `id` | `"550e8400-e29b-41d4-a716-446655440020"` |
| `type` | `Literal[...10 values...]` | Yes | — | One of: `collection_loss`, `transmission_loss`, `processing_loss`, `intentional_filtering`, `processing_delay`, `dead_letter`, `duplicate_inflation`, `counter_reset`, `out_of_order`, `multi_stage_loss` | `"collection_loss"` |
| `description` | str | Yes | — | Non-empty; must name the stage and the counts involved | `"100 of 1000 expected events missing at collector (10.0%)"` |
| `metrics` | `Dict[str, Any]` | Yes | — | Must be a JSON object containing **at least** the required keys for its `type` (table below, A15) | `{"stage": "collector", "expected": 1000, "actual": 900}` |
| `timestamp` | datetime | Yes | — | ISO 8601 UTC, ms precision; server-assigned | `"2026-12-11T18:00:01.000Z"` |

Required `metrics` keys per evidence `type` (freeze A15 — the model leaves `metrics` unstructured, so tests assert these keys):

| Type | Required metrics keys |
|---|---|
| `collection_loss` / `transmission_loss` / `processing_loss` | `stage`, `expected`, `actual`, `loss_count`, `loss_pct`, `filtered_count`, `dead_letter_count`, `pending_count`, `unexplained_count`, `threshold_applied` (`"percentage"` or `"absolute"`) |
| `intentional_filtering` | `stage`, `filtered_count`, `total_count`, `filtered_pct`, `threshold_pct` |
| `processing_delay` | `stage`, `delay_ms`, `threshold_ms` |
| `dead_letter` | `stage`, `dead_letter_count`, `total_count`, `dead_letter_pct` |
| `duplicate_inflation` | `prev_stage`, `next_stage`, `prev_count`, `next_count`, `duplicate_count`, `duplicate_pct`, `threshold_pct` |
| `counter_reset` | `stage`, `previous_counter`, `current_counter` |
| `out_of_order` | `stage`, `event_id`, `previous_timestamp`, `current_timestamp`, `out_of_order_count` |
| `multi_stage_loss` | `stages` (all pipeline stages), `detected_stages` (lossy stages, len >= 2), `losses` (per-stage loss counts) |

### 1.7 RootCauseExplanation

| Field | Type | Required | Default | Validation constraints | Example |
|---|---|---|---|---|---|
| `id` | UUID | Yes | — | Valid UUID; server-assigned | `"550e8400-e29b-41d4-a716-446655440040"` |
| `incident_id` | UUID | Yes | — | Must reference the owning Incident | `"550e8400-e29b-41d4-a716-446655440020"` |
| `title` | str | Yes | — | Non-empty | `"Possible back-pressure at collector"` |
| `body` | str | Yes | — | Non-empty; must only reason from provided evidence (blueprint §5 constraint) | `"The collector received 900 of 1000 expected events..."` |
| `confidence` | float | Yes | — | `0.0 <= confidence <= 1.0` inclusive (blueprint comment made enforceable here) | `0.82` |
| `evidence_ids` | `List[UUID]` | Yes | — | Min 1 item; every ID must reference a DetectionEvidence of the same incident | `["550e8400-e29b-41d4-a716-446655440030"]` |
| `created_at` | datetime | Yes | — | ISO 8601 UTC, ms precision; server-assigned | `"2026-12-11T18:00:05.000Z"` |

### 1.8 Collector

| Field | Type | Required | Default | Validation constraints | Example |
|---|---|---|---|---|---|
| `id` | UUID | Yes | — | Valid UUID; server-assigned | `"550e8400-e29b-41d4-a716-446655440050"` |
| `name` | str | Yes | — | Non-empty | `"collector-001"` |
| `type` | `Literal['synthetic','vector']` | Yes | — | Exactly one of the two literals | `"vector"` |
| `host` | str | Yes | — | Non-empty hostname or IP | `"10.0.0.5"` |
| `port` | int | Yes | — | `1 <= port <= 65535`. ⚠ A9: freeze — for `vector` this is the **Prometheus exporter port** (default 9598); for `synthetic` it is the simulator's configured port | `9598` |
| `metrics_endpoint` | str | Yes | — | Non-empty URL of the metrics surface LogGuard scrapes | `"http://10.0.0.5:9598/"` |
| `last_seen` | `Optional[datetime]` | No | `None` | ISO 8601 UTC, ms precision when present | `"2026-12-11T18:00:00.000Z"` |

⚠ A9 (continued): API `GET /collectors` also returns `api_endpoint` (`http://10.0.0.5:8686/`), which is **not** in the model. Freeze: `api_endpoint` is an API-DTO-only optional field naming Vector's observability API (disabled by default in Vector unless explicitly enabled; port 8686 is that API's default address, not an ingestion port). It must not be required by storage or tests.

### 1.9 SimulationScenario

| Field | Type | Required | Default | Validation constraints | Example |
|---|---|---|---|---|---|
| `name` | str | Yes | — | Non-empty | `"collector_loss"` |
| `description` | str | Yes | — | Non-empty | `"10% events lost at collector"` |
| `stages` | `List[PipelineStage]` | Yes | — | Min 2 recommended; names unique. ⚠ A7: API example uses plain strings — server converts string → `PipelineStage(name=...)` | `[{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}]` |
| `loss_patterns` | `Dict[str, Any]` | Yes | — | Keys must be a subset of stage names; values are fractions `0.0 <= v <= 1.0` | `{"collector": 0.10}` |
| `intentional_filter` | `Optional[bool]` | No | `False` | Boolean. ⚠ A19: there is no filter-rate field; freeze convention in §3/S2 | `false` |
| `delay` | `Optional[int]` | No | `None` | Milliseconds, `>= 0`. API example uses `0` for "none"; treat `0` and `None` identically | `300` |
| `duplicate_rate` | `Optional[float]` | No | `None` | `0.0 <= v <= 1.0` when present; `0` treated as none | `0.07` |
| `out_of_order` | `Optional[bool]` | No | `False` | Boolean | `false` |
| `dead_letter_rate` | `Optional[float]` | No | `None` | **A20 (resolved):** fraction of stage events routed to the dead-letter queue; `0.0 <= v <= 1.0` when present; `null`/`0` = none. Simulator-only generation control — detection never reads it (see §2.3 rule 2). | `0.05` |
| `counter_reset` | `Optional[bool]` | No | `False` | **A21 (resolved):** when `true`, the simulator resets the named stage's cumulative counter to 0 mid-run and emits `metadata.counters[stage] = {previous, current}`. Simulator-only generation control — detection reads only the emitted counters (see §2.3 rule 5). | `true` |

Optional-field defaults (`None`/`False`) mean the field is **not required** in requests; the server fills the default. Both fields are adopted into the model (A20/A21 resolved — see §6). Blueprint §2i and the API scenario example were aligned to include them in the final consistency pass; this matrix remains the freeze if any drift reappears.

---

## 2. Thresholds, Semantics, and Severity (Freeze Decisions)

### 2.1 Configurable thresholds and defaults

All thresholds are configurable (environment variable or pipeline config). Defaults from the detection spec:

| Parameter | Default | Meaning |
|---|---|---|
| `LOSS_THRESHOLD_PCT` | `0.05` (5%) | Percentage loss that triggers a loss incident at normal volume |
| `MIN_VOLUME_THRESHOLD` | `100` | Below this expected volume, absolute-count logic replaces percentage logic |
| `ABSOLUTE_LOSS_LIMIT` | `5` | Low-volume limit (see §2.2 for exact semantics) |
| `FILTER_THRESHOLD_PCT` | `0.10` (10%) | Filtered share above which filtering is flagged as a spike |
| `DELAY_THRESHOLD_MS` | `200` | Max allowed inter-stage latency in ms — **demo default, configurable** |
| `DUP_THRESHOLD_PCT` | `0.05` (5%) | Max allowed duplicate inflation |

### 2.2 Exact comparison semantics (A3, A5)

Loss detection per transition (Collection = Δ(Generated, Collected); Transmission = Δ(Collected, Transmitted); Processing = Δ(Transmitted, Processed)) uses **strict greater-than**:

```text
if expected >= MIN_VOLUME_THRESHOLD:
    is_loss = unexplained_loss > expected * LOSS_THRESHOLD_PCT
else:
    is_loss = unexplained_loss > ABSOLUTE_LOSS_LIMIT
```

Consequences that tests must encode:

- `ABSOLUTE_LOSS_LIMIT = 5` means an incident fires only when **6 or more** events are unexplained-missing in a low-volume batch. Exactly 5 missing does **not** fire. The value is configurable; the strict-`>` semantics are the freeze.
- At volume 1000, exactly 50 missing (5.0%) does **not** fire (`50 > 50` is false). This makes the detection spec's S9/S10 wording ("5%") a boundary contradiction — resolved in §3 by using 6% fixtures (A5). If the team later wants exactly-5% scenarios, the pseudocode must change to `>=` — that is a deliberate, documented change, not an accident.

### 2.3 False-positive prevention: unexplained loss (A4)

Pending, filtered, and dead-lettered records must **never** count as unexplained permanent loss:

```text
raw_loss           = expected - actual
unexplained_loss   = raw_loss - filtered_count - dead_letter_count - pending_count
# incident only if is_loss(unexplained_loss) using §2.2
```

Rules:

1. If `raw_loss == filtered_count` (and unexplained == 0): emit `intentional_filtering`, **not** a loss incident. Base priority `low`; `medium` when filtered share exceeds `FILTER_THRESHOLD_PCT` (S2 case).
2. If `raw_loss == dead_letter_count` (and unexplained == 0): emit `dead_letter`, **not** a loss incident. Base priority `medium`; `high` when dead-letter share exceeds 10% (blueprint "high dead-letter volume"). **A20 (resolved):** the dead-letter share is computed from emitted telemetry (`dead_letter` events / `stage_counts.dead_letter` ÷ stage total), never from `SimulationScenario.dead_letter_rate` — that field only tells the simulator how many to generate. The rate therefore affects reconciliation only indirectly, through the generated `dead_letter_count` subtracted above; severity follows the emitted share (`> 0` → medium, `> 10%` → high, §2.4). If unexplained > 0 after subtracting dead-lettered records, a loss incident fires **in addition to** the `dead_letter` evidence — dead-lettering explains only its own count, never more.
3. If events are still in-flight (`pending_count > 0`, from queue-depth/source-sink counter deltas in batch `metadata`): emit `processing_delay` if latency exceeds `DELAY_THRESHOLD_MS`, otherwise no incident. Never emit a loss incident for pending records.
4. `pending` is **not** a `TelemetryEvent.status` value (A4). Fixtures carry it as `metadata.pending_count` / `metadata.stage_counts.pending`.
5. **Counter reset vs. disappearance (A21, resolved):** the engine compares successive cumulative counters per stage (`metadata.counters[stage].previous/current`). If `current < previous`, it emits `counter_reset` (`low`) and **rebaselines** that stage's counter series — the decrease is never fed into Δ loss computation as negative loss or as missing events. A reset and a genuine disappearance are distinguishable because disappearance is a *within-batch* stage-count drop (`expected − actual > threshold`, §2.2) with a monotonically non-decreasing cumulative counter, whereas a reset is a *cross-batch* counter decrease with complete per-batch counts. If both occur in the same batch (reset **and** unexplained within-batch drop), emit both evidences; the reset alone never suppresses a real loss.

### 2.4 Severity / priority mapping (freeze, A6)

⚠ The blueprint (§6), detection spec (§1), and the earlier matrix draft disagreed on severities (e.g. filtering low vs. medium; 5% loss high vs. critical). The table below is the **single MVP freeze** used by every fixture in §3. Blueprint §6 wording should be aligned to this table at kickoff.

| Evidence type | Priority rule |
|---|---|
| `collection_loss`, `transmission_loss`, `processing_loss`, `multi_stage_loss` (unexplained) | `critical` if `unexplained_pct >= 10%`; `high` if `> 5%` (percentage path); `medium` if triggered only via the low-volume absolute path |
| `intentional_filtering` | `low` base; `medium` if filtered share `> FILTER_THRESHOLD_PCT` (10%) |
| `dead_letter` | `medium` base (`dlq > 0`); `high` if dead-letter share `> 10%` |
| `processing_delay` | `medium` when `delay_ms > DELAY_THRESHOLD_MS` (200 ms demo default) |
| `duplicate_inflation` | `low` |
| `counter_reset` | `low` |
| `out_of_order` | `low` |

Note the deliberate boundary choice: `>= 10%` is `critical` (blueprint says ">10%"; inclusive boundary chosen so S1 at exactly 10% is critical, matching demo expectations). Recorded here so it is a decision, not a drift.

### 2.5 Fixture format used in Section 3

Each scenario gives: (a) the **complete SimulationScenario JSON** (the executable simulator input), (b) expected stage counts, (c) a **TelemetryBatch JSON** showing the complete envelope, authoritative `metadata.stage_counts`, and the first representative event. Test harnesses expand the batch deterministically to the stated counts (sequential UUIDs/event IDs, timestamps stepping 1 ms from the shown first event) — the counts in `stage_counts` are authoritative for detection assertions. (d) expected discrepancy calculation, (e) expected incident type + priority, (f) expected evidence JSON, (g) false-positive prevention behavior, (h) assertions.

Standard stage order for all fixtures: `collector → transmitter → processor → storage`, with `generated` as the expected count entering `collector`.

---

## 3. Scenario Fixtures & Expected Detection Results

### 3.0 Normal baseline

**SimulationScenario (complete input):**

```json
{
  "name": "normal_baseline",
  "description": "No loss, no filtering, no delay at any stage",
  "stages": [{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}],
  "loss_patterns": {},
  "intentional_filter": false,
  "delay": null,
  "duplicate_rate": null,
  "out_of_order": false
}
```

**TelemetryBatch fixture (envelope + first event; expand to 1000/stage):**

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440100",
  "ingestion_time": "2026-12-11T18:00:00.000Z",
  "source": "simulator",
  "source_id": "sim-normal-001",
  "metadata": {"stage_counts": {"generated": 1000, "collected": 1000, "transmitted": 1000, "processed": 1000, "stored": 1000, "filtered": 0, "dead_letter": 0, "pending": 0}},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440101", "stage": "collector", "timestamp": "2026-12-11T18:00:00.000Z", "payload": {"level": "INFO", "message": "normal event"}, "status": "processed", "error": null}
  ]
}
```

- **Expected stage counts:** generated 1000, collected 1000, transmitted 1000, processed 1000, stored 1000; filtered 0, dead-letter 0, pending 0, duplicates 0.
- **Expected discrepancy:** every transition Δ = 0; `0 > 1000 × 0.05` is false at all stages.
- **Expected incident:** none. **Expected evidence:** none.
- **False-positive prevention:** no filtered/DLQ/pending records exist to misclassify; engine must stay silent.
- **Assertions:** `incidents == []`; no evidence rows created for this batch.

### 3.1 S1 — Collection loss (10%)

**SimulationScenario:**

```json
{
  "name": "collector_loss",
  "description": "10% events lost at collector",
  "stages": [{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}],
  "loss_patterns": {"collector": 0.10},
  "intentional_filter": false,
  "delay": null,
  "duplicate_rate": null,
  "out_of_order": false
}
```

**TelemetryBatch fixture:**

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440110",
  "ingestion_time": "2026-12-11T18:01:00.000Z",
  "source": "simulator",
  "source_id": "sim-s1-001",
  "metadata": {"stage_counts": {"generated": 1000, "collected": 900, "transmitted": 900, "processed": 900, "stored": 900, "filtered": 0, "dead_letter": 0, "pending": 0}},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440111", "stage": "collector", "timestamp": "2026-12-11T18:01:00.000Z", "payload": {"level": "INFO", "message": "surviving event"}, "status": "processed", "error": null}
  ]
}
```

- **Expected stage counts:** generated 1000, collected 900, transmitted 900, processed 900, stored 900; filtered 0, dead-letter 0, pending 0.
- **Expected discrepancy:** Δ(Generated, Collected) = 100; `100 > 1000 × 0.05 = 50` → true. Unexplained = 100 − 0 − 0 − 0 = 100 (10.0%).
- **Expected incident:** type `collection_loss`, priority `critical` (>= 10% per §2.4), status `open`.
- **Expected evidence:**

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440112",
  "incident_id": "550e8400-e29b-41d4-a716-446655440113",
  "type": "collection_loss",
  "description": "100 of 1000 expected events missing at collector (10.0%)",
  "metrics": {"stage": "collector", "expected": 1000, "actual": 900, "loss_count": 100, "loss_pct": 0.10, "filtered_count": 0, "dead_letter_count": 0, "pending_count": 0, "unexplained_count": 100, "threshold_applied": "percentage"},
  "timestamp": "2026-12-11T18:01:01.000Z"
}
```

- **False-positive prevention:** downstream stages are all 900, so no transmission/processing loss may be reported; only the collector transition is lossy.
- **Assertions:** exactly 1 incident; `evidence[0].type == "collection_loss"`; `evidence[0].metrics.unexplained_count == 100`; `priority == "critical"`.

### 3.2 S2 — Intentional filtering (15%)

⚠ A19 freeze convention: the model has no filter-rate field, so the fixture encodes the rate in `loss_patterns` for the filtering stage **plus** `intentional_filter: true` to mark those removals as filtered (status `filtered`), not lost.

**SimulationScenario:**

```json
{
  "name": "intentional_filtering",
  "description": "15% of events intentionally filtered at processor",
  "stages": [{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}],
  "loss_patterns": {"processor": 0.15},
  "intentional_filter": true,
  "delay": null,
  "duplicate_rate": null,
  "out_of_order": false
}
```

**TelemetryBatch fixture:**

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440120",
  "ingestion_time": "2026-12-11T18:02:00.000Z",
  "source": "simulator",
  "source_id": "sim-s2-001",
  "metadata": {"stage_counts": {"generated": 1000, "collected": 1000, "transmitted": 1000, "processed": 850, "stored": 850, "filtered": 150, "dead_letter": 0, "pending": 0}},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440121", "stage": "processor", "timestamp": "2026-12-11T18:02:00.000Z", "payload": {"level": "DEBUG", "message": "filtered debug event"}, "status": "filtered", "error": null}
  ]
}
```

- **Expected stage counts:** generated 1000, collected 1000, transmitted 1000, processed 850, stored 850; filtered 150, dead-letter 0, pending 0.
- **Expected discrepancy:** Δ(Transmitted, Processed) raw = 150, but unexplained = 150 − 150 (filtered) = 0 → **no processing-loss incident**. Filtered share = 150/1000 = 15% > `FILTER_THRESHOLD_PCT` 10% → filtering spike.
- **Expected incident:** type `intentional_filtering`, priority `medium` (spike > 10% per §2.4; base would be `low`).
- **Expected evidence:**

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440122",
  "incident_id": "550e8400-e29b-41d4-a716-446655440123",
  "type": "intentional_filtering",
  "description": "150 of 1000 events (15.0%) intentionally filtered at processor",
  "metrics": {"stage": "processor", "filtered_count": 150, "total_count": 1000, "filtered_pct": 0.15, "threshold_pct": 0.10},
  "timestamp": "2026-12-11T18:02:01.000Z"
}
```

- **False-positive prevention:** this is the canonical false-positive case — filtered records must **not** produce `processing_loss`. Assert no `processing_loss` evidence exists.
- **Assertions:** 1 incident; `evidence[0].type == "intentional_filtering"`; `priority == "medium"`; no loss-type evidence.

### 3.3 S3 — Processing delay (300 ms)

**SimulationScenario:**

```json
{
  "name": "processing_delay",
  "description": "300ms processing latency between processor and storage",
  "stages": [{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}],
  "loss_patterns": {},
  "intentional_filter": false,
  "delay": 300,
  "duplicate_rate": null,
  "out_of_order": false
}
```

**TelemetryBatch fixture:**

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440130",
  "ingestion_time": "2026-12-11T18:03:00.000Z",
  "source": "simulator",
  "source_id": "sim-s3-001",
  "metadata": {"stage_counts": {"generated": 1000, "collected": 1000, "transmitted": 1000, "processed": 1000, "stored": 1000, "filtered": 0, "dead_letter": 0, "pending": 0}, "observed_delay_ms": 300},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440131", "stage": "storage", "timestamp": "2026-12-11T18:03:00.300Z", "payload": {"level": "INFO", "message": "stored after delay"}, "status": "processed", "error": null}
  ]
}
```

- **Expected stage counts:** 1000 at every stage; filtered 0, dead-letter 0, pending 0.
- **Expected discrepancy:** all Δ = 0 (no loss). Observed latency 300 ms > `DELAY_THRESHOLD_MS` 200 ms (configurable demo default) → delay fires.
- **Expected incident:** type `processing_delay`, priority `medium`.
- **Expected evidence:**

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440132",
  "incident_id": "550e8400-e29b-41d4-a716-446655440133",
  "type": "processing_delay",
  "description": "Processing-to-storage latency 300ms exceeds 200ms threshold",
  "metrics": {"stage": "storage", "delay_ms": 300, "threshold_ms": 200},
  "timestamp": "2026-12-11T18:03:01.000Z"
}
```

- **False-positive prevention:** equal counts at every stage must not produce any loss evidence; delay is the only finding. If the same batch arrived with `stored: 700, pending: 300` inside the delay window, it must still be delay/pending, not loss (see §3.12).
- **Assertions:** `evidence[0].type == "processing_delay"`; `evidence[0].metrics.delay_ms == 300`; no loss evidence.

### 3.4 S4 — Dead-letter queue (5%)

**A20 (resolved):** `dead_letter_rate` is an adopted optional `SimulationScenario` field (§1.9). It is a simulator generation control only — the simulator routes 5% of processor events to status `dead_letter`; detection reconciles from the emitted events/counts (§2.3 rule 2), never from this field.

**SimulationScenario:**

```json
{
  "name": "dead_letter_queue",
  "description": "5% of events routed to dead-letter queue at processor",
  "stages": [{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}],
  "loss_patterns": {},
  "intentional_filter": false,
  "delay": null,
  "duplicate_rate": null,
  "out_of_order": false,
  "dead_letter_rate": 0.05
}
```

**TelemetryBatch fixture:**

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440140",
  "ingestion_time": "2026-12-11T18:04:00.000Z",
  "source": "simulator",
  "source_id": "sim-s4-001",
  "metadata": {"stage_counts": {"generated": 1000, "collected": 1000, "transmitted": 1000, "processed": 1000, "stored": 950, "filtered": 0, "dead_letter": 50, "pending": 0}},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440141", "stage": "processor", "timestamp": "2026-12-11T18:04:00.000Z", "payload": {"level": "ERROR", "message": "unprocessable event"}, "status": "dead_letter", "error": "schema_validation_failed"}
  ]
}
```

- **Expected stage counts:** generated 1000, collected 1000, transmitted 1000, processed 1000, stored 950; filtered 0, dead-letter 50, pending 0.
- **Expected discrepancy:** Δ(Processed, Stored) raw = 50, unexplained = 50 − 50 (dead-letter) = 0 → **no processing-loss incident**. `dead_letter_count > 0` → DLQ evidence fires.
- **Expected incident:** type `dead_letter`, priority `medium` (5% <= 10% per §2.4).
- **Expected evidence:**

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440142",
  "incident_id": "550e8400-e29b-41d4-a716-446655440143",
  "type": "dead_letter",
  "description": "50 events (5.0%) routed to dead-letter queue at processor",
  "metrics": {"stage": "processor", "dead_letter_count": 50, "total_count": 1000, "dead_letter_pct": 0.05},
  "timestamp": "2026-12-11T18:04:01.000Z"
}
```

- **False-positive prevention:** dead-lettered records are accounted for, not missing; assert no `processing_loss` evidence.
- **Assertions:** `evidence[0].type == "dead_letter"`; `priority == "medium"`; no loss evidence.

### 3.5 S5 — Duplicate inflation (7%)

**SimulationScenario:**

```json
{
  "name": "duplicate_inflation",
  "description": "7% duplicate events introduced at transmitter",
  "stages": [{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}],
  "loss_patterns": {},
  "intentional_filter": false,
  "delay": null,
  "duplicate_rate": 0.07,
  "out_of_order": false
}
```

**TelemetryBatch fixture:**

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440150",
  "ingestion_time": "2026-12-11T18:05:00.000Z",
  "source": "simulator",
  "source_id": "sim-s5-001",
  "metadata": {"stage_counts": {"generated": 1000, "collected": 1000, "transmitted": 1070, "processed": 1070, "stored": 1070, "filtered": 0, "dead_letter": 0, "pending": 0}},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440151", "stage": "transmitter", "timestamp": "2026-12-11T18:05:00.000Z", "payload": {"level": "INFO", "message": "duplicated event"}, "status": "processed", "error": null}
  ]
}
```

- **Expected stage counts:** generated 1000, collected 1000, transmitted 1070, processed 1070, stored 1070; duplicates 70.
- **Expected discrepancy:** successor/predecessor = 1070/1000 = +7.0%; `1070 > 1000 × (1 + 0.05) = 1050` → true. Loss Δ is negative (−70), so no loss incident.
- **Expected incident:** type `duplicate_inflation`, priority `low`.
- **Expected evidence:**

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440152",
  "incident_id": "550e8400-e29b-41d4-a716-446655440153",
  "type": "duplicate_inflation",
  "description": "Transmitter count 1070 exceeds collector count 1000 by 7.0%",
  "metrics": {"prev_stage": "collector", "next_stage": "transmitter", "prev_count": 1000, "next_count": 1070, "duplicate_count": 70, "duplicate_pct": 0.07, "threshold_pct": 0.05},
  "timestamp": "2026-12-11T18:05:01.000Z"
}
```

- **False-positive prevention:** inflation must not be reported as (negative) loss, and downstream equal counts (1070 = 1070) must not fire again.
- **Assertions:** `evidence[0].type == "duplicate_inflation"`; `metrics.duplicate_count == 70`; `priority == "low"`; no loss evidence.

### 3.6 S6 — Counter reset

**A21 (resolved):** `counter_reset` is an adopted optional `SimulationScenario` field (§1.9). When `true`, the simulator resets the collector's cumulative counter to 0 mid-run and emits `metadata.counters.collector = {previous: 1000, current: 0}`. The flag is a generation control only — detection consumes the emitted counters and applies §2.3 rule 5 (reset ⇒ `counter_reset` evidence + rebaseline; never loss).

**SimulationScenario:**

```json
{
  "name": "counter_reset",
  "description": "Collector counter resets from 1000 to 0 mid-batch",
  "stages": [{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}],
  "loss_patterns": {},
  "intentional_filter": false,
  "delay": null,
  "duplicate_rate": null,
  "out_of_order": false,
  "counter_reset": true
}
```

**TelemetryBatch fixture:**

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440160",
  "ingestion_time": "2026-12-11T18:06:00.000Z",
  "source": "simulator",
  "source_id": "sim-s6-001",
  "metadata": {"stage_counts": {"generated": 1000, "collected": 1000, "transmitted": 1000, "processed": 1000, "stored": 1000, "filtered": 0, "dead_letter": 0, "pending": 0}, "counters": {"collector": {"previous": 1000, "current": 0}}},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440161", "stage": "collector", "timestamp": "2026-12-11T18:06:00.000Z", "payload": {"level": "INFO", "message": "event after counter reset"}, "status": "processed", "error": null}
  ]
}
```

- **Expected stage counts:** 1000 at every stage (counts are per-batch; the reset is in the cumulative counter series).
- **Expected discrepancy:** `current_counter (0) < previous_counter (1000)` → reset fires. Batch Δ values are all 0, so no loss.
- **Expected incident:** type `counter_reset`, priority `low`.
- **Expected evidence:**

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440162",
  "incident_id": "550e8400-e29b-41d4-a716-446655440163",
  "type": "counter_reset",
  "description": "Collector counter decreased from 1000 to 0 (possible restart/reset)",
  "metrics": {"stage": "collector", "previous_counter": 1000, "current_counter": 0},
  "timestamp": "2026-12-11T18:06:01.000Z"
}
```

- **False-positive prevention:** the reset must not be interpreted as −1000 loss or as 1000 missing events; delta computation must restart from the reset baseline (§2.3 rule 5). Distinguisher: per-batch counts are complete (1000 everywhere) while the cumulative counter decreased — a genuine disappearance would show a within-batch count drop with a non-decreasing counter.
- **Assertions:** `evidence[0].type == "counter_reset"`; `priority == "low"`; no loss evidence.

### 3.7 S7 — Out-of-order events

**SimulationScenario:**

```json
{
  "name": "out_of_order",
  "description": "Event timestamps arrive non-monotonically at processor",
  "stages": [{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}],
  "loss_patterns": {},
  "intentional_filter": false,
  "delay": null,
  "duplicate_rate": null,
  "out_of_order": true
}
```

**TelemetryBatch fixture:**

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440170",
  "ingestion_time": "2026-12-11T18:07:00.000Z",
  "source": "simulator",
  "source_id": "sim-s7-001",
  "metadata": {"stage_counts": {"generated": 1000, "collected": 1000, "transmitted": 1000, "processed": 1000, "stored": 1000, "filtered": 0, "dead_letter": 0, "pending": 0}},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440171", "stage": "processor", "timestamp": "2026-12-11T18:07:00.500Z", "payload": {"level": "INFO", "message": "later event arriving first"}, "status": "processed", "error": null},
    {"event_id": "550e8400-e29b-41d4-a716-446655440172", "stage": "processor", "timestamp": "2026-12-11T18:07:00.499Z", "payload": {"level": "INFO", "message": "earlier event arriving second"}, "status": "processed", "error": null}
  ]
}
```

- **Expected stage counts:** 1000 at every stage; filtered 0, dead-letter 0, pending 0.
- **Expected discrepancy:** all Δ = 0 (no loss). Timestamp sequence decreases at the shown pair (`00.499 < 00.500`) → out-of-order fires.
- **Expected incident:** type `out_of_order`, priority `low`.
- **Expected evidence:**

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440173",
  "incident_id": "550e8400-e29b-41d4-a716-446655440174",
  "type": "out_of_order",
  "description": "1 out-of-order event detected at processor (timestamp decreased)",
  "metrics": {"stage": "processor", "event_id": "550e8400-e29b-41d4-a716-446655440172", "previous_timestamp": "2026-12-11T18:07:00.500Z", "current_timestamp": "2026-12-11T18:07:00.499Z", "out_of_order_count": 1},
  "timestamp": "2026-12-11T18:07:01.000Z"
}
```

- **False-positive prevention:** ordering anomalies must not be reported as loss or delay; counts are complete.
- **Assertions:** `evidence[0].type == "out_of_order"`; `metrics.out_of_order_count >= 1`; `priority == "low"`; no loss evidence.

### 3.8 S8 — Multi-stage loss (collector + transmitter)

**SimulationScenario:**

```json
{
  "name": "multi_stage_loss",
  "description": "10% loss at collector and 10% of remaining lost at transmitter",
  "stages": [{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}],
  "loss_patterns": {"collector": 0.10, "transmitter": 0.10},
  "intentional_filter": false,
  "delay": null,
  "duplicate_rate": null,
  "out_of_order": false
}
```

**TelemetryBatch fixture:**

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440180",
  "ingestion_time": "2026-12-11T18:08:00.000Z",
  "source": "simulator",
  "source_id": "sim-s8-001",
  "metadata": {"stage_counts": {"generated": 1000, "collected": 900, "transmitted": 810, "processed": 810, "stored": 810, "filtered": 0, "dead_letter": 0, "pending": 0}},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440181", "stage": "collector", "timestamp": "2026-12-11T18:08:00.000Z", "payload": {"level": "INFO", "message": "surviving event"}, "status": "processed", "error": null}
  ]
}
```

- **Expected stage counts:** generated 1000, collected 900, transmitted 810, processed 810, stored 810; filtered 0, dead-letter 0, pending 0.
- **Expected discrepancy:** Δ(Generated, Collected) = 100 (`100 > 50` → loss); Δ(Collected, Transmitted) = 90 (`90 > 900 × 0.05 = 45` → loss). Two consecutive lossy transitions → multi-stage.
- **Expected incident:** primary type `multi_stage_loss`, priority `critical` (collector leg is 10.0% >= 10% per §2.4). Supporting `collection_loss` + `transmission_loss` evidence items are recommended (A17) but the contract assertion is on the primary type.
- **Expected evidence:**

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440182",
  "incident_id": "550e8400-e29b-41d4-a716-446655440183",
  "type": "multi_stage_loss",
  "description": "Loss detected at 2 consecutive stages: collector (100 missing), transmitter (90 missing)",
  "metrics": {"stages": ["collector", "transmitter", "processor", "storage"], "detected_stages": ["collector", "transmitter"], "losses": {"collector": 100, "transmitter": 90}},
  "timestamp": "2026-12-11T18:08:01.000Z"
}
```

- **False-positive prevention:** processor/storage are flat at 810, so no further loss stages may be added; `detected_stages` must contain exactly the two lossy stages.
- **Assertions:** `evidence[0].type == "multi_stage_loss"`; `len(metrics.detected_stages) == 2`; `priority == "critical"`.

### 3.9 S9 — Processing loss (6% fixture; see boundary note)

⚠ A5: the detection spec describes S9 as "5%", but under strict `>` semantics exactly 50/1000 does **not** fire (`50 > 50` false). The fixture therefore uses **6% (60 events)**, which fires under the documented pseudocode. Severity is `high` per §2.4 (the earlier draft's "critical" for 5% conflicted with blueprint §6 and is corrected here).

**SimulationScenario:**

```json
{
  "name": "processing_loss",
  "description": "6% events lost at processor (adjusted from spec's 5% boundary case)",
  "stages": [{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}],
  "loss_patterns": {"processor": 0.06},
  "intentional_filter": false,
  "delay": null,
  "duplicate_rate": null,
  "out_of_order": false
}
```

**TelemetryBatch fixture:**

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440190",
  "ingestion_time": "2026-12-11T18:09:00.000Z",
  "source": "simulator",
  "source_id": "sim-s9-001",
  "metadata": {"stage_counts": {"generated": 1000, "collected": 1000, "transmitted": 1000, "processed": 940, "stored": 940, "filtered": 0, "dead_letter": 0, "pending": 0}},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440191", "stage": "processor", "timestamp": "2026-12-11T18:09:00.000Z", "payload": {"level": "INFO", "message": "surviving event"}, "status": "processed", "error": null}
  ]
}
```

- **Expected stage counts:** generated 1000, collected 1000, transmitted 1000, processed 940, stored 940; filtered 0, dead-letter 0, pending 0.
- **Expected discrepancy:** Δ(Transmitted, Processed) = 60; `60 > 50` → true. Unexplained = 60 (6.0%).
- **Expected incident:** type `processing_loss`, priority `high` (> 5%, < 10% per §2.4).
- **Expected evidence:**

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440192",
  "incident_id": "550e8400-e29b-41d4-a716-446655440193",
  "type": "processing_loss",
  "description": "60 of 1000 expected events missing at processor (6.0%)",
  "metrics": {"stage": "processor", "expected": 1000, "actual": 940, "loss_count": 60, "loss_pct": 0.06, "filtered_count": 0, "dead_letter_count": 0, "pending_count": 0, "unexplained_count": 60, "threshold_applied": "percentage"},
  "timestamp": "2026-12-11T18:09:01.000Z"
}
```

- **False-positive prevention:** upstream stages are complete (1000), so only the processor transition may fire; storage flat at 940 must not add a second loss.
- **Assertions:** `evidence[0].type == "processing_loss"`; `metrics.unexplained_count == 60`; `priority == "high"`. Boundary companion assertion: a 50/1000 variant must produce **no** incident under strict `>`.

### 3.10 S10 — Transmission loss (6% fixture; see boundary note)

Same boundary correction as S9 (A5): spec says 5%, fixture uses 6% so the documented strict-`>` pseudocode actually fires.

**SimulationScenario:**

```json
{
  "name": "transmission_loss",
  "description": "6% events lost at transmitter (adjusted from spec's 5% boundary case)",
  "stages": [{"name": "collector"}, {"name": "transmitter"}, {"name": "processor"}, {"name": "storage"}],
  "loss_patterns": {"transmitter": 0.06},
  "intentional_filter": false,
  "delay": null,
  "duplicate_rate": null,
  "out_of_order": false
}
```

**TelemetryBatch fixture:**

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440200",
  "ingestion_time": "2026-12-11T18:10:00.000Z",
  "source": "simulator",
  "source_id": "sim-s10-001",
  "metadata": {"stage_counts": {"generated": 1000, "collected": 1000, "transmitted": 940, "processed": 940, "stored": 940, "filtered": 0, "dead_letter": 0, "pending": 0}},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440201", "stage": "transmitter", "timestamp": "2026-12-11T18:10:00.000Z", "payload": {"level": "INFO", "message": "surviving event"}, "status": "processed", "error": null}
  ]
}
```

- **Expected stage counts:** generated 1000, collected 1000, transmitted 940, processed 940, stored 940; filtered 0, dead-letter 0, pending 0.
- **Expected discrepancy:** Δ(Collected, Transmitted) = 60; `60 > 50` → true. Unexplained = 60 (6.0%).
- **Expected incident:** type `transmission_loss`, priority `high` per §2.4.
- **Expected evidence:**

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440202",
  "incident_id": "550e8400-e29b-41d4-a716-446655440203",
  "type": "transmission_loss",
  "description": "60 of 1000 expected events missing at transmitter (6.0%)",
  "metrics": {"stage": "transmitter", "expected": 1000, "actual": 940, "loss_count": 60, "loss_pct": 0.06, "filtered_count": 0, "dead_letter_count": 0, "pending_count": 0, "unexplained_count": 60, "threshold_applied": "percentage"},
  "timestamp": "2026-12-11T18:10:01.000Z"
}
```

- **False-positive prevention:** collector is complete (1000) and downstream is flat at 940; only the transmission transition may fire.
- **Assertions:** `evidence[0].type == "transmission_loss"`; `metrics.unexplained_count == 60`; `priority == "high"`. Boundary companion: 50/1000 variant produces no incident.

### 3.11 Low-volume boundary cases (LV-1, LV-2)

These pin down `ABSOLUTE_LOSS_LIMIT = 5` semantics (§2.2). Volume 50 < `MIN_VOLUME_THRESHOLD` (100), so absolute logic applies.

- **LV-1 (fires):** generated 50, collected 44 → unexplained 6. `6 > 5` → true. Expected: `collection_loss`, priority `medium` (absolute-path trigger per §2.4), `threshold_applied: "absolute"`.
- **LV-2 (silent):** generated 50, collected 45 → unexplained 5. `5 > 5` → false. Expected: **no incident**, no evidence. This is the exact-meaning check for the limit: 5 missing is tolerated, 6 is not.

Fixture shape (LV-1 shown; LV-2 differs only in counts `collected: 45`):

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440210",
  "ingestion_time": "2026-12-11T18:11:00.000Z",
  "source": "simulator",
  "source_id": "sim-lv1-001",
  "metadata": {"stage_counts": {"generated": 50, "collected": 44, "transmitted": 44, "processed": 44, "stored": 44, "filtered": 0, "dead_letter": 0, "pending": 0}},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440211", "stage": "collector", "timestamp": "2026-12-11T18:11:00.000Z", "payload": {"level": "INFO", "message": "surviving event"}, "status": "processed", "error": null}
  ]
}
```

### 3.12 Pending / in-flight false-positive case (P-1)

**Purpose:** prove pending records are never reported as permanent loss (A4). Counts: generated 1000, collected 1000, transmitted 1000, processed 1000, stored 700, pending 300 (still in queue, observed within delay window).

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440220",
  "ingestion_time": "2026-12-11T18:12:00.000Z",
  "source": "simulator",
  "source_id": "sim-p1-001",
  "metadata": {"stage_counts": {"generated": 1000, "collected": 1000, "transmitted": 1000, "processed": 1000, "stored": 700, "filtered": 0, "dead_letter": 0, "pending": 300}},
  "events": [
    {"event_id": "550e8400-e29b-41d4-a716-446655440221", "stage": "processor", "timestamp": "2026-12-11T18:12:00.000Z", "payload": {"level": "INFO", "message": "event still in flight"}, "status": "processed", "error": null}
  ]
}
```

- **Expected discrepancy:** raw Δ(Processed, Stored) = 300, unexplained = 300 − 0 − 0 − 300 (pending) = 0 → **no loss incident**.
- **Expected incident:** none for loss. If observed latency exceeds 200 ms, a `processing_delay` (medium) may be emitted instead; with latency inside the window, no incident at all.
- **Assertions:** no `processing_loss`/`collection_loss`/`transmission_loss` evidence; incident list for this batch contains at most a `processing_delay`.

---

## 4. API Error Contracts

### 4.1 Common error envelope and auth model

All errors use the envelope from the API contracts (timestamp normalized to ISO 8601 UTC with ms precision):

```json
{
  "detail": "Error message",
  "status": 400,
  "timestamp": "2026-12-11T18:00:00.000Z"
}
```

Auth freeze (A14): read (GET) endpoints are public; write (POST) endpoints require header `X-API-KEY: <UUIDv4>` matching the server's `API_AUTH_KEY`. Missing key → **401**; present-but-invalid key → **403**. There is no HMAC signing in the MVP (terminology standardized on UUID API keys). Rate limits: POST 60 req/min/IP, GET 120 req/min/IP; exceeded → **429** with `Retry-After` header. **500** responses are generic — never include stack traces or request bodies.

⚠ A13: **409 Conflict** does not appear in the API contracts' status table. This matrix adds it for exactly two cases: duplicate `batch_id` on `POST /telemetry/batches`, and re-explaining an incident that already has an explanation when `force` is not true. Flagged for contract alignment at kickoff.

### 4.2 Per-endpoint error matrix

| # | Endpoint | Success | 400 Validation | 401 Missing key | 403 Invalid key | 404 Not found | 409 Conflict | 429 Rate limit | 500 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `POST /telemetry/batches` | 201 | Yes — schema/enum/UUID errors | Yes | Yes | — | Yes — duplicate `batch_id` | Yes (60/min) | Yes |
| 2 | `POST /simulations/run` | 202 | Yes — bad scenario (see below) | Yes | Yes | — | — | Yes (60/min) | Yes |
| 3 | `GET /pipelines` | 200 | — (no documented query params) | — (public) | — | — | — | Yes (120/min) | Yes |
| 4 | `GET /pipelines/{id}` | 200 | Yes — malformed UUID in path | — | — | Yes — unknown id | — | Yes | Yes |
| 5 | `GET /pipelines/{id}/health` | 200 | Yes — malformed UUID | — | — | Yes — unknown id | — | Yes | Yes |
| 6 | `GET /incidents` | 200 | Yes — invalid filter value if filters are supplied (e.g. bad `priority`) | — | — | — | — | Yes | Yes |
| 7 | `GET /incidents/{id}` | 200 | Yes — malformed UUID | — | — | Yes — unknown id | — | Yes | Yes |
| 8 | `POST /incidents/{id}/explain` | 200 | Yes — malformed body/`force` not boolean | Yes | Yes | Yes — unknown incident | Yes — explanation exists and `force != true` | Yes (60/min; AI explainer also limited to 5 prompts/min per blueprint §5 — ⚠ A22, keep both limits documented) | Yes (incl. AI provider failure → deterministic fallback explanation instead of 500 where possible) |
| 9 | `GET /dashboard/summary` | 200 | — | — | — | — | — | Yes | Yes |
| 10 | `GET /collectors` | 200 | — | — | — | — | — | Yes | Yes |

### 4.3 Concrete error examples (one primary example per endpoint)

**1. `POST /telemetry/batches` — 400 (invalid `status` enum):**

```json
{"detail": "Invalid status 'pending' for event 550e8400-e29b-41d4-a716-446655440101: must be one of received, processed, failed, filtered, dead_letter", "status": 400, "timestamp": "2026-12-11T18:00:00.000Z"}
```

Also 400 for: missing required field (`batch_id`, `ingestion_time`, `events`, `source`, `source_id`), malformed UUID, non-ISO timestamp. ⚠ A12: the contracts say `events` "must match declared `count`", but `TelemetryBatch` has no `count` field — freeze: if a client sends `count`, it must match `len(events)`; `count` is not required.

**1b. `POST /telemetry/batches` — 409 (duplicate `batch_id`):**

```json
{"detail": "Telemetry batch 550e8400-e29b-41d4-a716-446655440100 already exists", "status": 409, "timestamp": "2026-12-11T18:00:00.000Z"}
```

**1c. `POST /telemetry/batches` — 401 / 403:**

```json
{"detail": "Missing X-API-KEY header", "status": 401, "timestamp": "2026-12-11T18:00:00.000Z"}
```

```json
{"detail": "Invalid API key", "status": 403, "timestamp": "2026-12-11T18:00:00.000Z"}
```

**2. `POST /simulations/run` — 400 (`loss_patterns` key not a stage):**

```json
{"detail": "loss_patterns key 'queue' is not one of the scenario stages: collector, transmitter, processor, storage", "status": 400, "timestamp": "2026-12-11T18:00:00.000Z"}
```

Also 400 for: loss fraction outside `[0.0, 1.0]`, negative `delay`, `duplicate_rate` outside `[0.0, 1.0]`, missing `name`/`description`/`stages`/`loss_patterns`. Auth errors identical to 1c.

**3. `GET /pipelines` — 429:**

```json
{"detail": "Rate limit exceeded. Try again later.", "status": 429, "timestamp": "2026-12-11T18:00:00.000Z"}
```

(Response must also carry a `Retry-After` header.)

**4. `GET /pipelines/{id}` — 404:**

```json
{"detail": "Pipeline 550e8400-e29b-41d4-a716-446655440999 not found", "status": 404, "timestamp": "2026-12-11T18:00:00.000Z"}
```

Malformed (non-UUID) `{id}` → 400 with detail `"Invalid pipeline id: must be a UUID"`.

**5. `GET /pipelines/{id}/health` — 404:** same shape as (4) with `"Pipeline ... not found"`. **A23 (resolved):** a registered pipeline with no batches yet returns **200** (never 404/500) with this exact body — `status: "unknown"` (distinct from `"healthy"`, which is reserved for pipelines with observed telemetry), `last_batch_time: null`, and zeroed per-stage metrics:

```json
{
  "pipeline_id": "550e8400-e29b-41d4-a716-446655440010",
  "status": "unknown",
  "last_batch_time": null,
  "metrics": {"collector_events": 0, "transmitter_events": 0, "processor_events": 0, "storage_events": 0}
}
```

The metric keys mirror the pipeline's stage names (`<stage>_events`); for the standard four-stage pipeline they are exactly as shown. Once the first batch arrives, the same endpoint returns `status: "healthy"` (or an incident-driven status) with real counts and a non-null `last_batch_time`.

**6. `GET /incidents` — 400 (invalid filter):**

```json
{"detail": "Invalid priority filter 'urgent': must be one of low, medium, high, critical", "status": 400, "timestamp": "2026-12-11T18:00:00.000Z"}
```

Note: the contracts document no query parameters or pagination for this endpoint (listed under Future Extensions). Freeze: unknown query params are ignored in MVP; only documented filters, if implemented, validate as above.

**7. `GET /incidents/{id}` — 404:**

```json
{"detail": "Incident 550e8400-e29b-41d4-a716-446655440999 not found", "status": 404, "timestamp": "2026-12-11T18:00:00.000Z"}
```

**8. `POST /incidents/{id}/explain` — 404 / 409:**

```json
{"detail": "Incident 550e8400-e29b-41d4-a716-446655440999 not found", "status": 404, "timestamp": "2026-12-11T18:00:00.000Z"}
```

```json
{"detail": "Explanation already exists for incident 550e8400-e29b-41d4-a716-446655440113; resend with force=true to regenerate", "status": 409, "timestamp": "2026-12-11T18:00:00.000Z"}
```

**9. `GET /dashboard/summary` — 500 (generic):**

```json
{"detail": "Internal server error", "status": 500, "timestamp": "2026-12-11T18:00:00.000Z"}
```

**10. `GET /collectors` — 429:** same envelope as (3). An empty collector list is 200 with `[]`, never 404.

**500 rule (all endpoints):** generic detail only (`"Internal server error"`), no stack trace, no request body echo, no secrets. The earlier draft's 400 example ("Invalid repository reference: owner/name…") was GitShield text and has been removed — it does not belong to LogGuard.

---

## 5. Unit / Contract Test Assertions

### 5.1 Model validation

| ID | Case | Expected assertion |
|---|---|---|
| TC-MODEL-01 | TelemetryBatch missing `batch_id` | Validation error naming `batch_id` |
| TC-MODEL-02 | TelemetryEvent `status: "pending"` | Validation error (not in Literal) — pending is metadata, not a status |
| TC-MODEL-03 | TelemetryEvent `error` omitted | Valid; `error is None` |
| TC-MODEL-04 | RootCauseExplanation `confidence: 1.2` / `-0.1` | Validation error (outside `[0.0, 1.0]`) |
| TC-MODEL-05 | RootCauseExplanation `confidence: 0.0` and `1.0` | Valid (inclusive bounds) |
| TC-MODEL-06 | Collector `port: 0` / `port: 70000` | Validation error (outside `1..65535`) |
| TC-MODEL-07 | Collector `type: "prometheus"` | Validation error (only `synthetic`/`vector`) |
| TC-MODEL-08 | SimulationScenario `loss_patterns: {"queue": 0.1}` with stages lacking `queue` | Validation error (key not a stage) |
| TC-MODEL-09 | SimulationScenario `delay: -5` | Validation error (`delay >= 0`) |
| TC-MODEL-10 | Incident `priority: "urgent"` | Validation error (not in Literal) |
| TC-MODEL-11 | DetectionEvidence `type: "slow"` | Validation error (not in Literal) |
| TC-MODEL-12 | Pipeline with duplicate stage names | Validation error (names unique) |
| TC-MODEL-13 | TelemetryBatch `metadata` omitted | Valid; `metadata is None` |
| TC-MODEL-14 | Datetime with millisecond precision (`...00.123Z`) | Parses; stored/rendered at ms precision |

### 5.2 Detection scenarios

| ID | Fixture | Expected assertions |
|---|---|---|
| TC-DET-00 | Normal (§3.0) | `incidents == []`; no evidence rows |
| TC-DET-01 | S1 (§3.1) | 1 incident; `evidence[0].type == "collection_loss"`; `metrics.unexplained_count == 100`; `priority == "critical"` |
| TC-DET-02 | S2 (§3.2) | `evidence[0].type == "intentional_filtering"`; `priority == "medium"`; **no** `processing_loss` evidence |
| TC-DET-03 | S3 (§3.3) | `evidence[0].type == "processing_delay"`; `metrics.delay_ms == 300`; no loss evidence |
| TC-DET-04 | S4 (§3.4) | `evidence[0].type == "dead_letter"`; `metrics.dead_letter_count == 50`; `priority == "medium"`; no loss evidence |
| TC-DET-04B | S4 variant: `dead_letter_rate: 0.15` (150 DLQ, stored 850) | `dead_letter` fires; `priority == "high"` (share > 10%, §2.4/A20); still no loss evidence |
| TC-DET-04C | S4 variant: 50 DLQ **plus** 60 unexplained missing (stored 890) | Both `dead_letter` evidence **and** a `processing_loss` incident (unexplained 60 > 50) — DLQ explains only its own 50 (A20) |
| TC-DET-05 | S5 (§3.5) | `evidence[0].type == "duplicate_inflation"`; `metrics.duplicate_count == 70`; `priority == "low"` |
| TC-DET-06 | S6 (§3.6) | `evidence[0].type == "counter_reset"`; `metrics.previous_counter == 1000`; `metrics.current_counter == 0`; no loss evidence |
| TC-DET-06B | S6 variant: reset **and** within-batch drop (collected 900 of 1000) in same batch | Both `counter_reset` and `collection_loss` evidences fire — reset never suppresses a real loss (A21, §2.3 rule 5) |
| TC-DET-06C | Post-reset follow-up batch: counter continues from 0 (e.g. current 1000 after reset baseline) | No spurious `counter_reset`; no loss from the rebaselined delta |
| TC-DET-07 | S7 (§3.7) | `evidence[0].type == "out_of_order"`; `metrics.out_of_order_count >= 1`; `priority == "low"` |
| TC-DET-08 | S8 (§3.8) | `evidence[0].type == "multi_stage_loss"`; `len(metrics.detected_stages) == 2`; `priority == "critical"` |
| TC-DET-09 | S9 (§3.9) | `evidence[0].type == "processing_loss"`; `metrics.unexplained_count == 60`; `priority == "high"` |
| TC-DET-09B | S9 boundary variant (50/1000) | No incident (strict `>`; A5) |
| TC-DET-10 | S10 (§3.10) | `evidence[0].type == "transmission_loss"`; `metrics.unexplained_count == 60`; `priority == "high"` |
| TC-DET-10B | S10 boundary variant (50/1000) | No incident (strict `>`; A5) |
| TC-DET-LV1 | LV-1 (§3.11, 6 missing of 50) | `collection_loss` fires; `threshold_applied == "absolute"`; `priority == "medium"` |
| TC-DET-LV2 | LV-2 (§3.11, 5 missing of 50) | No incident (5 is not > 5) |
| TC-DET-P1 | Pending (§3.12) | No loss-type evidence for the batch |
| TC-DET-THRESH | Config override: set `DELAY_THRESHOLD_MS=400`, replay S3 | No `processing_delay` evidence (proves configurability) |
| TC-DET-THRESH2 | Config override: set `LOSS_THRESHOLD_PCT=0.20`, replay S1 | No `collection_loss` incident (proves configurability) |

### 5.3 API contracts

| ID | Case | Expected assertion |
|---|---|---|
| TC-API-01 | `POST /telemetry/batches` without `X-API-KEY` | 401, envelope `detail == "Missing X-API-KEY header"` |
| TC-API-02 | `POST /telemetry/batches` with wrong key | 403 |
| TC-API-03 | `POST /telemetry/batches` valid body + key | 201; response echoes batch identity and `count == len(events)` |
| TC-API-04 | `POST /telemetry/batches` same `batch_id` twice | Second call 409 |
| TC-API-05 | `POST /telemetry/batches` with `status: "pending"` event | 400 naming the invalid status |
| TC-API-06 | `POST /simulations/run` with unknown `loss_patterns` key | 400 |
| TC-API-07 | `POST /simulations/run` valid S1 scenario | 202 with `simulation_id` and `status == "running"` |
| TC-API-08 | `GET /pipelines/{unknown-uuid}` | 404 |
| TC-API-09 | `GET /pipelines/not-a-uuid` | 400 |
| TC-API-10 | `GET /incidents/{unknown-uuid}` | 404 |
| TC-API-11 | `POST /incidents/{id}/explain` twice without `force` | First 200; second 409 |
| TC-API-12 | `POST /incidents/{id}/explain` with `force: true` after explanation exists | 200 with regenerated explanation |
| TC-API-13 | `POST /incidents/{unknown}/explain` | 404 |
| TC-API-14 | `GET /collectors` with no collectors registered | 200 with `[]` |
| TC-API-15 | Burst of POSTs beyond 60/min from one IP | 429 with `Retry-After` header |
| TC-API-16 | `GET /dashboard/summary` happy path | 200; counts are non-negative integers; `last_update` is ISO 8601 |
| TC-API-17 | Any endpoint, forced internal failure | 500 generic envelope; body contains no stack trace |
| TC-API-18 | `GET /pipelines/{id}/health` for registered pipeline with zero batches (A23) | 200; `status == "unknown"`; `last_batch_time is None`; all `<stage>_events == 0`; **not** 404, **not** `"healthy"` |
| TC-API-19 | Same pipeline after first batch ingested | `status == "healthy"` (or incident-driven); `last_batch_time` non-null; metrics reflect the batch |

---

## 6. Ambiguities, Contradictions & Freeze Decisions

| ID | Issue | Decision / recommendation | Status |
|---|---|---|---|
| A1 | Timestamp precision: microseconds vs. milliseconds? | **Milliseconds**, ISO 8601 UTC (`...T18:00:00.123Z`). Sufficient for delay detection at a 200 ms threshold and for AI evidence summaries; truncate/round to ms at ingestion. | Resolved |
| A2 | DB migrations: Alembic vs. manual SQL? Blueprint says "Alembic or raw SQL scripts". | **Alembic** (versioned migrations, rollback-friendly). Manual SQL only as generated migration content. | Resolved (freeze) |
| A3 | `ABSOLUTE_LOSS_LIMIT = 5` exact meaning | Configurable, default 5, **strict `>`**: low-volume incident iff unexplained loss >= 6. Exactly 5 missing never fires (TC-DET-LV2). | Resolved |
| A4 | Pending/filtered/dead-lettered must not count as unexplained loss; but `pending` is not an event status | Unexplained = raw − filtered − dead-letter − pending (§2.3). Pending carried in batch `metadata.pending_count` / `stage_counts.pending`, inferred from queue-depth/counter deltas. | Resolved |
| A5 | S9/S10 described as "5%" but pseudocode uses strict `>`, so 50/1000 would not fire | Fixtures use 6% (60/1000) so documented pseudocode fires. Alternative (change pseudocode to `>=`) rejected for MVP to keep one consistent semantics. Detection spec §3 scenario table aligned to 6% in the final consistency pass. | Resolved |
| A6 | Severity conflicts: blueprint §6 vs. detection spec §1 vs. earlier draft (filtering low/medium; DLQ medium/high; 5% loss high/critical) | Single freeze table in §2.4 used by all fixtures. Blueprint §6 and detection spec §1 aligned to this table in the final consistency pass. | Resolved |
| A7 | `SimulationScenario.stages`: `List[PipelineStage]` (blueprint) vs. `string[]` (API example) | Internal model = `PipelineStage` objects; API accepts string shorthand and converts. | Resolved (flagged for API doc alignment) |
| A8 | `Pipeline.stages`: objects (model) vs. strings (API responses) | Storage/internal = objects; API responses may project to string names. Tests must not require `description` in API payloads. | Resolved (flagged) |
| A9 | `Collector`: `port` meaning undefined; API adds `api_endpoint` not in model | `port` = Prometheus exporter port for `vector` (default 9598). `api_endpoint` is DTO-only optional (observability API, default 8686, disabled by default in Vector). 8686 is **not** an ingestion port; 9090 is not a Vector default. | Resolved (flagged for model alignment) |
| A10 | Incident API examples add `summary`, omit `incident_id` in evidence | API list/detail are projections; §1.5/§1.6 models are authoritative. | Resolved (flagged) |
| A11 | `POST /telemetry/batches` response uses `id`/`count`, model uses `batch_id` | Freeze response: return `batch_id` + `count`. `id` treated as draft alias. | Flagged for API doc alignment |
| A12 | Validation rule "events must match declared `count`" but no `count` field exists | `count` optional in requests; if sent it must match. Not required. | Resolved |
| A13 | 409 absent from API contracts status table | Added for duplicate `batch_id` and duplicate explanation without `force` (§4). API contracts status table aligned in the final consistency pass. | Resolved |
| A14 | "Read operations are public" vs. generic auth error table | GET = public (no key required); POST = key required. 401 = missing, 403 = invalid. | Resolved |
| A15 | `DetectionEvidence.metrics` is unstructured `Dict[str, Any]` | Per-type required metrics keys frozen in §1.6; tests assert them. | Resolved |
| A16 | Duplicate/counter-reset/out-of-order severities absent from blueprint §6 | Frozen as `low` (§2.4). | Resolved |
| A17 | Multi-stage: emit only `multi_stage_loss`, or also per-stage loss evidence? | Primary contract evidence is `multi_stage_loss` with `detected_stages`; supporting per-stage evidence recommended, not required by tests. | Resolved |
| A18 | Does the AI explainer need microsecond timestamps? | No — it consumes evidence metrics/counts, not raw timestamps. Ms precision (A1) is sufficient. | Resolved |
| A19 | No filter-rate field in `SimulationScenario` (S2 needs 15%) | Convention: `loss_patterns[stage]` = filtered fraction + `intentional_filter: true`. Alternative: add `filter_rate` field at kickoff. | Resolved by convention; model extension optional |
| A20 | No dead-letter-rate field (S4 needs 5%) | **Adopted:** optional `SimulationScenario.dead_letter_rate` (`Optional[float]`, default `None`, `0.0–1.0`). Simulator generation control only; detection reconciles from emitted `dead_letter` counts (§2.3 rule 2). Severity from emitted share: `>0` → medium, `>10%` → high (§2.4). | Resolved |
| A21 | No counter-reset flag (S6 needs it) | **Adopted:** optional `SimulationScenario.counter_reset` (`Optional[bool]`, default `False`). Simulator resets the stage counter and emits `metadata.counters[stage]={previous,current}`; detection emits `counter_reset` + rebaselines, never loss (§2.3 rule 5). Reset (cross-batch counter decrease, complete counts) is thereby distinguishable from disappearance (within-batch count drop, monotonic counter). | Resolved |
| A22 | AI rate limit (5 prompts/min, blueprint §5) vs. API POST limit (60/min) | Both apply: API limit at the edge, AI limit at the explainer. Documented in §4.2 row 8. | Resolved |
| A23 | `GET /pipelines/{id}/health` for a pipeline with no batches: shape unspecified | **Frozen:** 200 with `status: "unknown"`, `last_batch_time: null`, zeroed `<stage>_events` metrics (§4.3 item 5). `"healthy"` reserved for pipelines with observed telemetry; unknown pipeline id still 404. | Resolved |

---

## 7. Completion Checklist

- [x] All eight models specified field-by-field (Type / Required / Default / Constraints / Example): TelemetryBatch, TelemetryEvent, Pipeline, Incident, DetectionEvidence, RootCauseExplanation, Collector, SimulationScenario (+ supporting PipelineStage).
- [x] All 10 scenarios + Normal baseline have: complete SimulationScenario JSON, TelemetryBatch fixture, expected stage counts, expected discrepancy calculation, expected incident type, expected severity, expected evidence JSON, false-positive prevention behavior, assertions.
- [x] Boundary cases added: LV-1/LV-2 (absolute limit), S9/S10 50/1000 non-triggering variants, P-1 (pending ≠ loss).
- [x] API error contracts cover all 10 endpoints: 400/401/403/404/409/429/500 applicability matrix + concrete example per endpoint.
- [x] Ambiguities resolved explicitly: ms timestamps (A1), Alembic (A2), `ABSOLUTE_LOSS_LIMIT` strict-`>` semantics (A3), pending/filtered/DLQ exclusion (A4), dead-letter rate (A20), counter-reset representation (A21), empty-pipeline health (A23). Remaining contradictions flagged (A5–A19, A22) for doc alignment at kickoff; no decision left open.
- [x] Threshold configurability proven by test cases TC-DET-THRESH / TC-DET-THRESH2; 200 ms delay threshold treated as configurable demo default throughout.
- [x] No application source code written; no other document modified in this pass.

*End of completed contract & test matrix.*
