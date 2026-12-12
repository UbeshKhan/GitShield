# LogGuard Detection Specification

This document defines the ten detection algorithms used by the LogGuard detection engine, along with the simulator scenarios that generate the corresponding evidence. Each algorithm is expressed as a deterministic function that consumes telemetry data and produces `DetectionEvidence` objects.

## 1. Configurable Thresholds & Defaults

To avoid false positives and handle varying pipeline volumes, all thresholds are configurable via the `Pipeline` model or environment variables.

| Parameter | Default | Description |
|-----------|---------|-------------|
| `LOSS_THRESHOLD_PCT` | 0.05 (5%) | Percentage difference to trigger a loss incident. |
| `MIN_VOLUME_THRESHOLD` | 100 | Minimum events per batch to apply percentage-based detection. |
| `ABSOLUTE_LOSS_LIMIT` | 5 | Max events missing in low-volume batches (< MIN_VOLUME_THRESHOLD) before flagging. |
| `FILTER_THRESHOLD_PCT` | 0.10 (10%) | Expected percentage of intentional filtering. |
| `DELAY_THRESHOLD_MS` | 200 | Max allowed latency between stages before flagging delay (Demo Default). |
| `DUP_THRESHOLD_PCT` | 0.05 (5%) | Max allowed duplicate rate. |

### Handling Low-Volume Pipelines
For pipelines with < `MIN_VOLUME_THRESHOLD` (100) events, the engine switches from percentage-based logic to absolute count logic. 
- **`ABSOLUTE_LOSS_LIMIT = 5`**: An incident is only triggered if 6 or more events are missing. This prevents a single missing event (1% of 100) from triggering a high-priority alert in low-volume environments.

### Avoiding False Positives
Before flagging **Confirmed Permanent Loss**, the engine must:
1. Check `filtered` status counts: If `loss_count == filtered_count`, flag as `intentional_filtering` (low priority; medium when the filtered share exceeds `FILTER_THRESHOLD_PCT`).
2. Check `dead_letter` counts: If `loss_count == dead_letter_count`, flag as `dead_letter` (medium priority; high when the dead-letter share exceeds 10%).
3. Check `pending` queue metadata: If events are still in-flight/queued (based on source/sink counter deltas vs. queue depth), flag as `processing_delay` rather than loss.

---

## 2. Detection Algorithms

| # | Name | Trigger | Evidence Type | Pseudocode |
|---|------|---------|---------------|------------|
| 1 | **Collection Loss** | Δ(Generated, Collected) > Threshold | `collection_loss` | ```python
loss = gen - coll
if gen >= MIN_VOL:
    is_loss = loss > gen * LOSS_PCT
else:
    is_loss = loss > ABS_LIMIT
if is_loss and loss > (filtered + dlq):
    emit_evidence('collection_loss', ...)
``` |
| 2 | **Transmission Loss** | Δ(Collected, Transmitted) > Threshold | `transmission_loss` | Same logic as Collection Loss. |
| 3 | **Processing Loss** | Δ(Transmitted, Processed) > Threshold | `processing_loss` | Same logic as Collection Loss. |
| 4 | **Intentional Filtering** | `filtered` events > `FILTER_THRESHOLD_PCT` | `intentional_filtering` | ```python
if filtered / total > FILTER_PCT:
    emit_evidence('intentional_filtering', ...)
``` |
| 5 | **Processing Delays** | Latency > `DELAY_THRESHOLD_MS` | `processing_delay` | ```python
if (stored_ts - proc_ts).ms > DELAY_MS:
    emit_evidence('processing_delay', ...)
``` |
| 6 | **Dead‑Letter Queues** | `dead_letter` events > 0 | `dead_letter` | ```python
if dlq_count > 0:
    emit_evidence('dead_letter', ...)
``` |
| 7 | **Duplicate Inflation** | Successor stage count > Predecessor by *X%* | `duplicate_inflation` | ```python
if next_stage > prev_stage * (1 + DUP_PCT):
    emit_evidence('duplicate_inflation', ...)
``` |
| 8 | **Counter Resets** | `current_counter` < `previous_counter` | `counter_reset` | ```python
if curr < prev:
    emit_evidence('counter_reset', ...)
``` |
| 9 | **Out‑of‑Order Events** | Non-monotonic timestamps | `out_of_order` | ```python
if ts[i] < ts[i-1]:
    emit_evidence('out_of_order', ...)
``` |
| 10| **Multi‑Stage Loss** | Loss in >= 2 consecutive stages | `multi_stage_loss` | ```python
if len(detected_stages) >= 2:
    emit_evidence('multi_stage_loss', ...)
``` |

---

## 3. Simulator Scenarios

The simulator generates synthetic telemetry batches that exercise each detection algorithm.

| Scenario | Description | Expected Evidence |
|----------|-------------|-------------------|
| **S1** | Collector loss (10%) | `collection_loss` |
| **S2** | Intentional filtering (15%) | `intentional_filtering` |
| **S3** | Processing delay (300 ms) | `processing_delay` |
| **S4** | Dead‑letter queue (5%) | `dead_letter` |
| **S5** | Duplicate inflation (7%) | `duplicate_inflation` |
| **S6** | Counter reset | `counter_reset` |
| **S7** | Out‑of‑order events | `out_of_order` |
| **S8** | Multi‑stage loss (Coll + Trans) | `multi_stage_loss` |
| **S9** | Processing loss (6%) | `processing_loss` |
| **S10**| Transmission loss (6%) | `transmission_loss` |

---

## 4. Detection Flow

1. **Ingestion** receives `TelemetryBatch` from Vector or Simulator.
2. **Normalizer** converts raw metrics into `TelemetryEvent` objects.
3. **Persistence** stores events in `telemetry_events` table.
4. **Detection Engine** runs algorithms on the latest batch.
5. **Evidence** is stored in `detection_evidence` table.
6. **Incident** is created if any evidence indicates loss > threshold.
7. **AI Explainer** consumes evidence to produce `RootCauseExplanation`.
8. **Frontend** displays incident list and dashboard.

---

*This specification defines the core logic that must be implemented during the hackathon. All teams should reference it for consistency.*