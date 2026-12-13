# LogGuard + Vector Integration Setup

## Prerequisites

- Docker Desktop (or Docker Engine) installed and running.
- Python 3.13+ and Node.js 18+ (for local development).
- Git.

## Quick Start (Docker Compose)

### 1. Configure environment

```bash
# Compose reads .env from this directory (deployment/vector/);
# the template lives at the repo root.
cp ../../.env.example .env
# Edit .env and set:
#   API_AUTH_KEY=<your-uuid-v4-key>
#   DATABASE_URL=<PostgreSQL/Supabase connection string>
#   GROQ_API_KEY=<optional, for AI explanations>
#
# DATABASE_URL is required: this deployment path does not use SQLite.
```

### 2. Start services

```bash
cd deployment/vector
docker compose up -d
```

This starts:
- `gitshield-backend` on port 8000 (FastAPI + PostgreSQL via `DATABASE_URL`)
- `vector` on ports 8686 (API) and 9598 (Prometheus metrics)

### 3. Verify health

```bash
# LogGuard backend health
curl http://localhost:8000/api/v1/health

# Vector health
curl http://localhost:8686/health

# Vector metrics (Prometheus format)
curl http://localhost:9598/metrics
```

### 4. Feed sample logs

```bash
# Append a test log line to the monitored file
docker compose exec gitshield-backend sh -c \
  "echo '{\"timestamp\":\"2026-12-11T12:00:00Z\",\"level\":\"INFO\",\"message\":\"test event\"}' >> /var/log/logguard/app.log"
```

### 5. Verify ingestion in LogGuard

```bash
# Check pipeline health (counts should reflect ingested batches)
curl http://localhost:8000/api/v1/pipelines

# List incidents (detection runs on each batch)
curl http://localhost:8000/api/v1/incidents
```

### 6. View dashboard

Open `http://localhost:5173` (frontend dev server) or build and serve `frontend/dist/`.

## Vector Configuration Details

The `vector.toml` file configures this pipeline:
`file → parse_logs (VRL) → to_event (VRL) → batch_events (reduce) → to_batch (VRL) → HTTP sink`

| Component | Details |
|-----------|---------|
| **Source** | `file` — tails `/var/log/logguard/app.log` (live volume) and `/var/log/logguard-sample/app.log` (bind-mounted sample). Checkpoints are **on** (`ignore_checkpoints = false`), persisted in `data_dir = /var/lib/vector` (the `vector-data` volume), so restarts resume from the last offset instead of replaying the file |
| **Parse** | `remap` (VRL) — `parse_json` per line. Malformed lines are **dropped with a `warn` log** (`logguard: dropping malformed log line`) and never reach the API as valid-looking events |
| **Normalize** | `remap` (VRL) — builds one frozen `TelemetryEvent` per log line (parsed fields preserved; defaults only when a field is absent). Events without a timestamp are dropped with a warn log |
| **Batch** | `reduce` — collects up to `max_events = 1000` events into one batch (`merge_strategies.batch_event = "array"`). See the flush limitation below |
| **Envelope** | `remap` (VRL) — wraps the batch in the frozen `TelemetryBatch` envelope (below) |
| **Sink** | `http` — POSTs **one envelope per request** (`batch.max_events = 1`) to `http://gitshield-backend:8000/api/v1/telemetry/batches` with `X-API-KEY` header |
| **Metrics** | `prometheus_exporter` on port 9598, fed by the `internal_metrics` source (Vector's own counters) |
| **API** | Vector GraphQL/HTTP on port 8686 |

### Batching & flush limitation (verified with the real 0.38.0 binary)

- The `reduce` transform flushes **deterministically at `max_events`**.
- `expire_after_ms` is evaluated lazily in 0.38.0 and did **not** reliably
  flush a quiet tail in testing: a trailing partial batch (< 1000 events)
  may stay buffered until more events arrive. This affects latency, not
  durability (offsets checkpoint only after downstream delivery), but
  small-batch delivery should not be assumed timely. This limitation is
  documented, not hidden — see `vector.toml`.

### Delivery guarantees

**At-least-once.** Checkpoints prevent re-reading processed lines across
restarts, but a crash between delivery and checkpoint-write can re-send a
batch. LogGuard rejects exact re-delivery (duplicate `batch_id` → 409,
contract A13); re-sent batches carry fresh `batch_id`s, so at-least-once
duplicates are possible after a crash. Exactly-once is **not** guaranteed
by this topology.

### VRL Transform Output (TelemetryBatch)

The `reduce` batcher collects N normalized events, and the envelope
transform wraps them into one frozen `TelemetryBatch` (exactly what
`POST /api/v1/telemetry/batches` accepts — `batch_id`, `ingestion_time`,
`source`, `source_id`, `events[]` with
`event_id`/`stage`/`status`/`timestamp`/`payload`, plus `metadata`):

```json
{
  "batch_id": "<uuid>",
  "ingestion_time": "2026-12-11T12:00:00Z",
  "source": "vector",
  "source_id": "collector-001",
  "events": [
    {
      "event_id": "<uuid>",
      "stage": "collector",
      "status": "received",
      "timestamp": "2026-12-11T12:00:00Z",
      "payload": { "level": "INFO", "message": "test event" }
    }
  ],
  "metadata": {
    "vector_version": "0.38.0"
  }
}
```

## Local Development (without Docker)

### Backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

### Vector (binary)

Download Vector from https://vector.dev/download/ and run:

```bash
vector --config deployment/vector/vector.toml
```

## Troubleshooting

| Issue | Resolution |
|-------|------------|
| Docker daemon not running | Start Docker Desktop; verify with `docker info` |
| Backend health check fails | Check logs: `docker compose logs gitshield-backend` |
| Vector cannot reach backend | Ensure both services are on the same `logguard-net` network |
| 401 Unauthorized on ingestion | Verify `LOGGUARD_API_KEY` matches `API_AUTH_KEY` |
| 429 Too Many Requests | Rate limiter (100 req/min per IP); wait and retry |

## Architecture

```
┌─────────────┐     ┌──────────────┐     ┌─────────────────┐
│  App Logs   │────▶│    Vector    │────▶│  LogGuard API   │
│ (JSONL file)│     │ (VRL transform)│    │ (FastAPI)       │
└─────────────┘     └──────────────┘     └────────┬────────┘
                                                  │
                                                  ▼
                                         ┌─────────────────┐
                                         │   Detection     │
                                         │   Engine        │
                                         └────────┬────────┘
                                                  │
                                                  ▼
                                         ┌─────────────────┐
                                         │   Incidents     │
                                         │   + AI Explain  │
                                         └────────┬────────┘
                                                  │
                                                  ▼
                                         ┌─────────────────┐
                                         │   Dashboard     │
                                         │   (React)       │
                                         └─────────────────┘
```
