# LogGuard — Demo Walkthrough Script

End-to-end demo script for the 48H plan **Phase 6 (Deployment & Demo
Preparation)** and Launch Prep **Prompt 9 (Docker Deployment and Live Demo)**.
Every step below was verified live in CP-6 (see `LOGGUARD_CP6_REPORT.md`);
the only step that needs a running Docker daemon is the live Vector container
run (Step 6), which is called out explicitly.

> [!IMPORTANT]
> **Vector live runtime status:** the Vector config (`deployment/vector/vector.toml`)
> and compose file are complete, and the exact envelope the VRL transform
> produces was verified against the real backend (HTTP 201). The live
> container run is **blocked while the Docker daemon is unavailable** — start
> Docker Desktop, confirm with `docker info`, then run Step 6. Do not claim
> the live Vector run is verified until you have actually executed it.

## Prerequisites

- Backend dependencies installed (`backend/.venv`), frontend deps installed
  (`frontend/node_modules`).
- A write API key (any UUIDv4) for POST endpoints. Locally the test key
  `11111111-2222-4333-8444-555555555555` is used in the examples below —
  **never commit a real key**.

## Option A — Local dev (no Docker)

```powershell
# Terminal 1 — backend (from repo root)
cd C:\Projects\logguard\backend
$env:API_AUTH_KEY = "11111111-2222-4333-8444-555555555555"
$env:DATABASE_URL = "sqlite:///./logguard.db"
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — frontend (Vite dev server proxies /api -> 127.0.0.1:8000)
cd C:\Projects\logguard\frontend
npm run dev
```

Open <http://localhost:5173>. Paste the write API key into the **Write API
key** field (stored in `localStorage`, never committed).

## Option B — Docker Compose (backend + frontend + Vector)

```bash
# Compose reads .env from deployment/vector/ (the compose file's directory);
# the template lives at the repo root.
cp .env.example deployment/vector/.env
# Set API_AUTH_KEY=<uuidv4> (and optionally GROQ_API_KEY) in that .env — never commit .env
cd deployment/vector
docker compose up -d
```

This starts `logguard-backend` (:8000), `logguard-frontend` (:5173, nginx
serving the built SPA and proxying `/api` to the backend), and `vector`
(:8686 API, :9598 Prometheus exporter). Verify:

```bash
curl http://localhost:8000/api/v1/health
curl http://localhost:5173/            # dashboard shell
curl http://localhost:8686/health      # Vector API
curl http://localhost:9598/metrics     # Vector Prometheus exporter
```

## Demo steps (narrate each)

### 1. Healthy baseline — no false positive

In the dashboard **Simulator** panel, select `normal_baseline` and click
**Run simulation**.

- Expected: stage counts `1000/1000/1000/1000`, **no new incident**
  (total incidents unchanged). This proves the detector does not alert on a
  healthy pipeline.

### 2. Collector loss — critical incident

Run `collector_loss` (10% lost at collector).

- Expected: a **critical** `collection_loss` incident — 100 missing of 1000
  (10.0%). Open it: evidence shows `expected 1000, actual 900`.
- Security prioritization escalates core-stage permanent loss; note there is
  **no exploitability/reachability/CVSS** — LogGuard prioritizes by stage
  criticality and loss only (Blueprint §6).

### 3. Intentional filtering — not a loss incident

Run `intentional_filtering` (15% filtered at processor).

- Expected: a **medium** `intentional_filtering` incident (150 filtered) —
  correctly classified as intentional, not unexplained loss.

### 4. Transmission / processing loss — high

Run `transmission_loss` and `processing_loss` (6% each).

- Expected: **high** incidents (60 missing, 6.0% — above the 5% threshold,
  below the 10% critical line). Stage counts drop at the affected stage and
  stay down downstream.

### 5. AI explanation (deterministic fallback)

Open any incident and click **Explain** (needs the write key from the header
field).

- Expected: an explanation is generated and stored. Without a
  `GROQ_API_KEY` the deterministic fallback answers with confidence `0.5`;
  with one, Groq reasons only from the provided evidence (no invented
  counts). Re-explaining without `force` returns **409** (explanation exists).

### 6. Real Vector collector (requires Docker daemon)

```bash
cd deployment/vector
docker compose up -d
# Stream a log line into the monitored file:
docker compose exec logguard-backend sh -c \
  "echo '{\"timestamp\":\"2026-12-11T12:00:00Z\",\"level\":\"INFO\",\"message\":\"demo event\"}' >> /var/log/logguard/app.log"
```

- Expected: Vector tails the file, the VRL transform wraps the line in a
  `TelemetryBatch` envelope (`source:"vector"`, `source_id:"collector-001"`),
  and the HTTP sink POSTs it to `/api/v1/telemetry/batches` → **201**.
  Confirm via `GET /api/v1/pipelines/{id}/health` (counts reflect the batch)
  and the dashboard.
- Duplicate protection demo: re-POST the same `batch_id` → **409**; a fresh
  `batch_id` → **201** (contract A13).

### 7. Wrap-up

- Point out persistence: reload the dashboard — incidents, evidence, and
  explanations are re-fetched from the DB unchanged.
- Point out the disconnected state: stop the backend and the dashboard shows
  the disconnected banner with a retry action (test-covered; exercise live
  if time permits).

## Troubleshooting

| Symptom | Fix |
|---|---|
| `docker info` fails (`dockerDesktopLinuxEngine` pipe missing) | Start Docker Desktop; the daemon is required for Step 6 / Option B |
| 401/403 on Run/Explain | Paste the correct write API key (must match `API_AUTH_KEY`) |
| 409 on explain | An explanation already exists; use force-regenerate |
| Dashboard shows `—` for Generated | Frozen `/health` DTO exposes only `<stage>_events`; the generated count appears once a loss incident is selected |
