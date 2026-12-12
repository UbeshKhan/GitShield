# Pipeline Discrepancy Detection — Integration Interface (CP-15)

Feature branch: `feat/log-pipeline-discrepancy` (worktree `C:/Projects/GitShield-cp15`,
base commit `ab9f073`). CP-15 is additive: no shared file, schema, contract or
router is modified. CP-14 work is not touched.

Legend: **[implemented]** ships in this branch and is tested here.
**[integration]** must be wired by the host before the feature is live.

---

## 1. What the feature does **[implemented]**

It compares expected and observed event counts between pipeline stages:

```
source (generated) → collector → transmitter → processor → storage
```

Per transition and window it reports `expected`, `observed`, `missing` (raw gap),
`unexplained_missing` (gap no evidence can explain), `discrepancy_pct`,
`threshold_applied` and `state` (`confirmed` / `suspected` / `insufficient` /
`consistent`). Across windows it reports the first discrepancy stage, sudden
divergence, persistence, recovery, evidence and confidence.

The engine never claims an exact loss location unless every upstream transition
was measured and clean. Otherwise the location is reported as unconfirmed.

## 2. Code layout (all new files)

```
backend/app/logguard/detection/discrepancy/
  __init__.py      public exports
  models.py        frozen dataclasses exchanged with the host
  thresholds.py    DiscrepancyThresholds (all knobs configurable)
  analyzer.py      analyze_window + analyze_series (pure, no I/O)
  state.py         DiscrepancyTracker (dedup, recovery, provider protocol)
  adapter.py       batch -> observation, -> frozen Evidence/Incident
  views.py         UI-facing Pydantic DTOs
  router.py        read-only APIRouter factory
backend/tests/logguard/test_pipeline_discrepancy.py
backend/tests/logguard/test_pipeline_discrepancy_adapter.py
backend/tests/logguard/test_pipeline_discrepancy_contract.py
Testing Frontend/src/features/log-security/discrepancy/
  discrepancyTypes.ts, pipelineDiscrepancy.ts,
  PipelineDiscrepancyPanel.jsx, PipelineDiscrepancyPanel.test.jsx
```

## 3. Detection rules **[implemented]**

1. **Strict comparison.** Percentage path when `expected >= min_volume_threshold`
   (`unexplained > expected * loss_threshold_pct`), absolute path otherwise
   (`unexplained > absolute_missing_limit`) — the frozen spec convention.
2. **Accounted once.** `filtered` and `dead_letter` are consumed at the earliest
   transition with a drop and never subtracted again. `pending` is in flight: it
   reduces `unexplained_missing` but can never yield `confirmed`.
3. **Duplicates are not loss.** `observed > expected` is duplicate/retry
   inflation: `consistent` under `duplicate_tolerance_pct`, otherwise
   `suspected`. `missing` stays 0.
4. **Retries of a window.** Re-deliveries of the same `(source, window_start)`
   merge with per-key max, so a retry never opens a second incident.
5. **Timing.** An open window (`is_final=False`) or a late sample
   (`late_arrival_grace_seconds`) caps the state at `suspected`.
6. **Low volume.** One absolute-path window stays `suspected`; consecutive
   windows (`low_volume_confirm_windows`) confirm it (`low_volume_corroborated`).
7. **Missing counts are insufficient, never zero.** No count, no claim.
8. **Persistence.** `persist_windows` consecutive lossy windows (gap allowed:
   `max_window_gap_windows`) → `persistent` + evidence.
9. **Sudden divergence.** Clean → lossy, or a share jump ≥ `sudden_jump_pct`.
   Inflation-only windows count as clean.
10. **Recovery.** `recovery_windows` consecutive windows within
    `recovery_tolerance_pct` close the incident. Incomplete telemetry instead
    marks the incident `unverified`; recovery is never assumed.
11. **Location.** A finding's location is confirmed only when the window named
    that transition's stage as the first divergence and its evidence supported
    it. A downstream finding behind an upstream loss is unconfirmed.

**Severity:** suspected → `medium`, `high` at ≥ 10 %; confirmed → `medium`,
`high` above 5 %, `critical` at ≥ 10 %; a persistent medium becomes `high`.
**Confidence:** 0.85 confirmed / 0.5 suspected base, up for corroboration and
persistence, down for low volume, late arrival, pending events, out-of-order
delivery and an uncertain location. Values are clamped to 0.05–0.95.
**Dedup key:** `<pipeline_id>:<source_id>:<from_stage>-><to_stage>`.

## 4. Persisting evidence in the frozen contract **[implemented] / [integration]**

`adapter.to_detection_evidence()` maps CP-15 evidence onto the frozen 10-value
taxonomy. CP-15 only *uses* these types and removes none of them; the test
asserts the original ten are still present (a subset check, so another feature
may extend the Literal):

| CP-15 kind | frozen type |
|---|---|
| `stage_count_gap`, `persistent_discrepancy`, `sudden_divergence` | `collection_loss` (first stage), `transmission_loss` (second), `processing_loss` (later) |
| `pending_in_flight`, `late_arrival` | `processing_delay` |
| `duplicate_or_retry` | `duplicate_inflation` |
| `intentional_filtering`, `dead_letter` | same name |

Discrepancy numbers travel in `metrics` (unstructured by contract): 
`discrepancy_evidence_kind`, `state`, `expected`, `observed`,
`unexplained_count`, `discrepancy_pct`, `window_start`, `dedup_key`,
`source_id`. `insufficient_telemetry` and `recovery` have no faithful frozen
type and are deliberately not mapped.

`adapter.to_incident()` requires a `batch_id` (frozen `Incident` requires one).
Recommended: pass the batch that opened the window. Making
`incidents.batch_id` nullable is a schema change and needs CP-14 agreement.

## 5. Integration steps (exact)

Done on branch `feat/logguard-cp14-cp15-integration` (CP-16); section 10
records what was wired. The text below stays as the reference contract.

### 5.1 Router mounting **[integration]** — `backend/app/logguard/main.py`
```python
from app.logguard.detection.discrepancy.router import (
    build_router as build_discrepancy_router,
)
# inside build_router():
router.include_router(build_discrepancy_router(discrepancy_provider), prefix=API_V1)
```
`discrepancy_provider` is any `DiscrepancyProvider`; a `DiscrepancyTracker`
satisfies it. Create one tracker per pipeline definition, in app state.

### 5.2 Telemetry tracker feed **[integration]** — `backend/app/logguard/api/telemetry.py`
After the existing `detect(...)` call:
```python
tracker.record(observation_from_batch(batch, pipeline_id=UUID(pipeline.id)))
update = tracker.evaluate()
for discrepancy_incident in update.new_incidents:
    frozen = to_incident(discrepancy_incident, batch_id=batch.batch_id)
    if frozen is not None:
        repo.save_incident(frozen)
for discrepancy_incident in update.recovered_incidents:
    # Set status=closed on the stored incident, or record recovery evidence.
    ...
```
Untouched here: no ingestion duplication, no change to the existing detection
call or its incidents.

### 5.3 Database (only if state must persist) **[integration]**
Default is in memory. If windows must survive a restart, add one Alembic
revision with these two tables (nothing existing is altered):
```sql
CREATE TABLE pipeline_discrepancy_windows (
  id VARCHAR(32) PRIMARY KEY,
  pipeline_id VARCHAR(32) NOT NULL REFERENCES pipelines(id),
  source_id VARCHAR NOT NULL,
  window_start DATETIME NOT NULL,
  window_end DATETIME NOT NULL,
  counts JSON NOT NULL,
  received_at DATETIME NULL,
  is_final BOOLEAN NOT NULL DEFAULT 1,
  UNIQUE (pipeline_id, source_id, window_start)
);
CREATE INDEX ix_pdw_source
  ON pipeline_discrepancy_windows (pipeline_id, source_id, window_start);

CREATE TABLE pipeline_discrepancy_incident_state (
  dedup_key VARCHAR PRIMARY KEY,
  incident_id VARCHAR(32) NOT NULL,
  status VARCHAR NOT NULL,
  state VARCHAR NOT NULL,
  priority VARCHAR NOT NULL,
  recovery_status VARCHAR NOT NULL,
  first_discrepancy_stage VARCHAR NOT NULL,
  detected_at DATETIME NOT NULL,
  last_seen_at DATETIME NOT NULL,
  recovered_at DATETIME NULL,
  occurrence_count INTEGER NOT NULL,
  peak_discrepancy_pct FLOAT NOT NULL,
  missing_total INTEGER NOT NULL,
  revision INTEGER NOT NULL
);
```
Implement them with a `DiscrepancyStore` backed by the repository; the tracker
interface (`record`, `evaluate`, `list_incidents`, `list_analyses`) stays.

### 5.4 Frontend API **[integration]** — `services/api.ts`
```ts
export const getPipelineDiscrepancies = () =>
  request<DiscrepancyView[]>('/pipeline-discrepancies')
```
Types are ready in `discrepancy/discrepancyTypes.ts`.

### 5.5 Dashboard **[integration]** — `pages/LogSecurity.jsx`
```jsx
import PipelineDiscrepancyPanel from '../discrepancy/PipelineDiscrepancyPanel'
...
<PipelineDiscrepancyPanel views={discrepancies} onRefresh={reload} />
```
The panel is self-contained: it does not import `components/` or `lib/`, the
folders CP-14 is changing.

### 5.6 CP-14 coordination **[integration]**
* `telemetry.py`, `main.py`, `storage/models.py`, `pages/LogSecurity.jsx`,
  `services/api.ts`, `types.ts`, `components/` and `lib/` are shared. Agree on
  one controlled change per file. CP-15 never edits them while CP-14 works.
* Both features can create incidents. Distinguish them by
  `created_by`: CP-15 uses `system:pipeline-discrepancy`.
* Both may use `collection_loss`/`processing_loss` evidence types. CP-15
  evidence carries `discrepancy_evidence_kind` and `dedup_key` metrics.
* Do not deduplicate CP-15 incidents by batch: they span windows. Use
  `dedup_key`.
* CP-14's local work extends `EvidenceType` with four source-level types
  (`source_silence`, `volume_drop`, `intermittent_delivery`, `source_recovery`).
  CP-15 does not use or remove them; its adapter only emits the original ten.
  Adding types is compatible, removing or renaming them is not.
* CP-14's local `api/telemetry.py` already calls its own cross-batch detector
  after `detect(...)`. Add the CP-15 feed (5.2) in the same place, each in its
  own try/except so one feature's failure cannot drop a batch.

## 6. API (read-only) **[implemented]**

`GET /api/v1/pipeline-discrepancies` → latest window per source.
`GET /api/v1/pipeline-discrepancies/incidents` → feature-owned incidents.
`GET /api/v1/pipeline-discrepancies/sources/{source_id}` → one view or `null`.
No write endpoint: CP-15 does not re-implement telemetry ingestion.

## 7. Implemented vs integration-dependent

| Capability | Status |
|---|---|
| Window comparison, states, missing/pct/expected/observed | implemented, tested |
| First discrepancy stage + location certainty | implemented, tested |
| Sudden divergence, persistence, recovery | implemented, tested |
| Duplicate/retry, late window, out-of-order, low volume, insufficient telemetry | implemented, tested |
| Incident dedup, escalation, recovery close | implemented, tested |
| Evidence mapping to frozen types; frozen incident projection | implemented, tested |
| UI panel, types and helpers | implemented, tested (component tests; not viewed in a browser) |
| Live telemetry feed, API mount, persisted state, dashboard mount | integration-dependent |

## 8. Known limitations

* State is in memory until 5.3 is implemented.
* Only the `generated/collected/transmitted/processed/stored` keys are
  understood by default (`PipelineDefinition.count_keys` is configurable).
* One batch is one window unless metadata supplies `window_start`/`window_end`.
* Low-volume discrepancies need two windows to confirm.
* Batch-level tallies are attributed to the earliest dropping transition.
* A loss that moves to another stage opens a new incident; the old one recovers.
* Recovery evidence and insufficient telemetry stay out of the frozen
  `detection_evidence` table (no faithful type exists).

## 9. Rollback

CP-15 is one commit of new files only. To roll back before integration:
```bash
git checkout feat/logguard-consolidation   # in the CP-15 worktree, if reviewing
```
or drop the commit while on the branch:
```bash
git revert --no-edit <commit>
```
No data migration, config change or shared file is involved, so no other step is
needed. If 5.2/5.3 were integrated, remove the feed call and drop the two new
tables in a separate migration; existing incidents created by CP-15 remain
readable because they use the frozen schema.

---

## 10. Integration status (CP-16)

Branch `feat/logguard-cp14-cp15-integration` (worktree
`C:/Projects/GitShield-integration`), based on CP-14 `d41d04f` with CP-15
`f027abd` cherry-picked.

Done:

* **Ingestion feed** (`api/telemetry.py`): after the frozen `detect(...)` call
  and after CP-14's `evaluate_source_disappearance(...)`, each in its own
  `try/except`, so one detector failing never drops a batch.
* **Host glue** (`detection/pipeline_discrepancies.py`): one
  `DiscrepancyTracker` per pipeline, fed with
  `window_observation_from_batch`, persisting incidents through
  `StorageRepository.save_incident` with `batch_id` = the ingested batch and
  `created_by` = `system:pipeline-discrepancy`.
* **Recovery**: `update.recovered_incidents` sets the stored incident row to
  `closed`. Priorities escalate on `update.updated_incidents`; rows are never
  duplicated or downgraded.
* **API** (`main.py`): the read-only CP-15 router is mounted under `/api/v1`.
* **Dashboard** (`pages/LogSecurity.jsx`, `services/api.ts`): CP-15 panel next
  to CP-14's missing-sources section, with loading, empty and error states.

Persistence is deferred: window history is in memory, per process. Current
behavior after a restart:

1. The tracker is empty, so it treats the next finding as new. Before
   inserting, the host looks for an open `system:pipeline-discrepancy`
   incident whose evidence `dedup_key` matches. If one exists, the new
   incident reattaches to that row: priority escalates and a later recovery
   closes the existing row. **No duplicate open incident is created.**
2. History itself is still lost. After a restart, recovery needs
   `recovery_windows` fresh windows, persistence counters
   (`occurrence_count`, `peak_discrepancy_pct`) restart from the new window,
   and a discrepancy that moves to another transition opens a separate
   incident as before.
3. Tracker history grows with every window per source. There is no pruning
   yet. At one window per minute that is about 1440 samples per source per
   day, which is small but unbounded; a long-running process needs the
   persisted store (section 5.3) with a retention policy.

Production risk of the deferred store: after a deploy, an incident that was
open can stay `open` while its condition has ended, until new windows prove
recovery; and `GET /pipeline-discrepancies` returns only windows seen by the
current process.

Deduplication is per process and per `dedup_key`; the `dedup_key` is stored in
each frozen evidence item's `metrics`, so duplicates can still be found in the
database after a restart. Recovery evidence itself stays out of the frozen
`detection_evidence` table (no faithful type exists); recovery is visible as
the incident `status` change.

---

## 11. Persistent state (CP-16.2)

Section 5.3 is now implemented. CP-15 state survives a restart, and the
in-memory history is bounded by configuration.

**Tables (Alembic revision `b3e8c1a5d7f2`, new tables only):**

* `pipeline_discrepancy_windows` — one merged sample per
  `(pipeline_id, source_id, window_start)`; `UNIQUE` on those three columns.
  A duplicate or retried batch updates the row with per-key max counts, so it
  can never create a second window or lower a counter.
* `pipeline_discrepancy_incidents` — one row per `dedup_key` (state, priority,
  counters, recovery status, `revision`) plus `incident_row_id`, the frozen
  `incidents` row that displays it. Open rows are never deleted by retention.

**Lifecycle:** on first use a pipeline tracker is hydrated from the two tables
and its analyses are recomputed, so `GET /pipeline-discrepancies` answers with
stored windows right after a restart (`warm_trackers` runs in
`init_logguard_db`). Recovery counters resume, `detected_at` and the incident
id stay the same, and a recovery in progress continues instead of restarting.

**Transactions:** each ingestion writes inside a savepoint. A store failure
rolls back only CP-15 writes, never the telemetry batch, and drops the tracker
so the next batch rehydrates from the last committed state.

**Retention (settings, additive env vars):**

| Setting | Default | Effect |
|---|---|---|
| `DISCREPANCY_MAX_WINDOWS_PER_SOURCE` | 2880 | Hard cap per (pipeline, source); oldest windows are deleted |
| `DISCREPANCY_WINDOW_RETENTION_HOURS` | 48 | Age rule relative to the newest window of the source |
| `DISCREPANCY_STATE_RETENTION_DAYS` | 30 | Closed incident state older than this is deleted; open rows are always kept |

Retention runs after each evaluation. The age rule is skipped for a source
with an open incident, so a cleanup can never hide an unresolved discrepancy.

**Concurrency:** one tracker per pipeline, guarded by a per-tracker lock, and
a global lock for the tracker registry. The unique window constraint plus the
open-incident lookup keep concurrent ingestion from creating duplicate
incidents. Cross-process safety is described in section 12 (CP-16.3).

**Remaining limitations:** recovery evidence stays out of the frozen evidence
table. Tracker history is pruned per ingestion, not by a background job.

## 12. Multi-worker safety (CP-16.3)

CP-16.2 made the state durable, but every process still evaluated its own copy.
With several workers that is a lost update: two workers read the same history,
each advance its own counters, and the later commit overwrites the other.

**Coordination table.** `pipeline_discrepancy_state` (one row per pipeline) is
new in migration `c7d2e9f13a04`:

| Column | Meaning |
|---|---|
| `pipeline_id` | primary key, `CHAR(32)` hex like every other LogGuard id |
| `version` | incremented once per committed CP-15 unit of work |
| `updated_at` | naive UTC timestamp of the last bump |

**Write path.** The ingestion call commits the telemetry batch first, then the
CP-15 unit runs as its own short transaction under an exclusive lock taken
before the first read (`coordination.py`):

* SQLite: a dedicated engine whose transactions start with `BEGIN IMMEDIATE`,
  so a second worker waits at `busy_timeout` instead of reading a stale
  snapshot and failing at commit. The read-modify-write is atomic.
* PostgreSQL: `SELECT ... FOR UPDATE` on the pipeline's state row, so only the
  same pipeline is serialized.
* Inside the lock the worker compares `version` with the version its in-memory
tracker was built at. If they differ, another worker wrote, so the tracker is
dropped and hydrated from the committed tables before evaluation.
* Windows, incident counters and the version bump commit together. A duplicate
  window merges into the existing row (unique constraint plus per-key max), and
a repeated dedup key updates the same incident state row and the same frozen
incident row.
* Lock contention is retried `DISCREPANCY_STATE_MAX_ATTEMPTS` times. Since
  CP-16.3.1 a failure after the telemetry commit does not skip the batch: the
  durable job stays `pending` for retry (section 13), so the next drain picks
  it up from the committed state.

**Read path.** `GET /pipeline-discrepancies*` calls `provider.refresh(db)`,
which rebuilds any tracker whose durable version changed. A worker that never
saw the newest batches still answers with the newest stored windows and
incidents, so the API is consistent across workers and after a restart.

**Settings (additive env vars):**

| Setting | Default | Effect |
|---|---|---|
| `DISCREPANCY_STATE_SYNC_TIMEOUT_SECONDS` | 5 | Seconds to wait for the pipeline write lock |
| `DISCREPANCY_STATE_MAX_ATTEMPTS` | 3 | Attempts for the serialized unit before the error boundary |
| `DISCREPANCY_STATE_RETRY_DELAY_SECONDS` | 0.05 | Base delay between attempts (linear) |

**Deployment configurations.**

| Configuration | Status | Notes |
|---|---|---|
| One process, SQLite file | Supported | Lock is uncontended; behavior is CP-16.2 |
| Several workers on one host, SQLite file | Supported | `BEGIN IMMEDIATE` + `busy_timeout` serialize writers; write throughput is one transaction at a time |
| Several hosts, SQLite file on a network share | Not supported | SQLite file locking over NFS/SMB is unreliable |
| Several workers, PostgreSQL | Supported (code path) | Row lock per pipeline; the PostgreSQL branch is not covered by the SQLite test suite |
| In-memory SQLite | Test only | One connection, no cross-process locking |

**SQLite limits.** SQLite allows one writer for the whole database. Every
CP-15 unit therefore waits for other writers (telemetry ingestion included) and
the wait is bounded by `DISCREPANCY_STATE_SYNC_TIMEOUT_SECONDS`. A long
write transaction anywhere in the app delays discrepancy updates, and a worker
that times out leaves the durable job `pending` for retry (CP-16.3.1). For
high write rates use PostgreSQL.

**Guarantees under concurrency:** no lost window, no duplicated window row, no
duplicate open incident, counters never decrease, and the state row always
agrees with the frozen incident row it points at. A recurrence after a
recovery is a new incident (CP-15 semantics), so the frozen table can hold more
than one row for a dedup key over time; only one is open.

## 13. Durable retry / failed ingestion recovery (CP-16.3.1)

CP-16.3 left one gap: a telemetry batch could be committed, then CP-15
discrepancy processing could fail (SQLite write-lock timeout / worker crash)
after the ingestion transaction. The API logged a warning and the batch was
never retried, so CP-15 state could miss that batch permanently.

CP-16.3.1 adds a durable DB-backed outbox job per `(batch_id, pipeline_id)`.

**Table (migration `d8f3a1b2c4e5`, additive only):** `pipeline_discrepancy_jobs`

| Column | Meaning |
|---|---|
| `id` | job id (hex UUID) |
| `batch_id` / `pipeline_id` | unique work item (`UNIQUE(batch_id,pipeline_id)`) |
| `status` | `pending`, `processing`, `completed`, `failed` (terminal) |
| `attempts` / `max_attempts` | bounded retry counter |
| `last_error` | last failure message (truncated) |
| `claimed_by` / `claimed_at` / `lease_expires_at` | worker lease for crash recovery |
| `next_attempt_at` | backoff / retry schedule |
| `completed_at`, `created_at`, `updated_at` | audit timestamps |

**Transaction guarantee (core):** the job row is enqueued in the **same DB
transaction** as `TelemetryBatchRow` persistence (`enqueue_discrepancy_job()`
flushes inside the ingestion request transaction). The endpoint commits batch +
job together before any CP-15 processing/drain. Therefore a committed telemetry
batch always has a durable processing record; a failed enqueue rolls back the
whole ingestion transaction (no committed batch without job).

**Lifecycle:**
1. Ingest endpoint saves batch + enqueues pending job, then commits.
2. A bounded drain claims one eligible job (`pending` and due, or `processing`
   with expired lease) using an optimistic compare-and-update claim; on
   PostgreSQL the selection uses `FOR UPDATE SKIP LOCKED`.
3. Worker loads the committed batch, applies CP-15 observation under the
   existing CP-16.3 pipeline write lock/versioned transaction, then marks job
   `completed` only after successful CP-15 persistence commit.
4. Transient errors (lock timeout / operational/integrity) set job back to
   `pending` with exponential backoff (`next_attempt_at`) unless attempts are
   exhausted.
5. Unexpected errors retry similarly; exhausted attempts mark `failed`
   (terminal) with `last_error`. Terminal jobs remain visible.
6. Expired `processing` leases are reclaimable, so worker crashes do not strand
   jobs.

**Idempotency / at-least-once:** execution is at-least-once, not exactly-once.
A crash between CP-15 state commit and job completion can reprocess the same
batch. This is safe because window recording is max-merge per
`(pipeline,source,window)`, incident dedup uses stable dedup keys, and state is
rehydrated by version before apply. Reprocessing converges without duplicate
open incidents or counter corruption.

**API/contract impact:** no telemetry response shape changes. CP-14 runs in its
own error boundary before enqueue; CP-15 drain failures are logged and never
change the accepted batch response.

**Settings (additive env vars):**

| Setting | Default | Effect |
|---|---|---|
| `DISCREPANCY_JOB_MAX_ATTEMPTS` | 5 | Attempts before terminal `failed` |
| `DISCREPANCY_JOB_LEASE_SECONDS` | 30 | Lease before a crashed claim is reclaimable |
| `DISCREPANCY_JOB_RETRY_DELAY_SECONDS` | 1.0 | Base exponential backoff |
| `DISCREPANCY_JOB_RETRY_MAX_DELAY_SECONDS` | 60 | Backoff cap |
| `DISCREPANCY_JOB_DRAIN_LIMIT` | 20 | Max jobs per inline drain pass (0 disables) |

**Limitations:** inline drain is best-effort and bounded (no background worker
loop added); jobs are reclaimed on next drain/startup opportunity. PostgreSQL
claim path (`FOR UPDATE SKIP LOCKED`) is implemented but not verified by a real
PostgreSQL integration test in this worktree (SQLite is tested, including real
separate processes).
