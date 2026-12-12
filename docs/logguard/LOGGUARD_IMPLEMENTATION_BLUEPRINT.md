# LogGuard Implementation Blueprint

This document outlines the overall architecture, repository layout, data models, database schema, Vector integration, AI explanation contract, security model, and ownership responsibilities for the LogGuard system. It is intended to guide the team during the 48‑hour hackathon.

## 1. Repository Structure

```
logguard-experiment/
├── backend/                 # FastAPI backend
│   ├── app/                 # Main application code
│   │   ├── __init__.py
│   │   ├── main.py           # Application factory, entry point
│   │   ├── config.py         # Settings & validation
│   │   ├── models/           # Pydantic models
│   │   │   ├── telemetry.py
│   │   │   ├── pipeline.py
│   │   │   ├── incident.py
│   │   │   ├── detection.py
│   │   │   └── collector.py
│   │   ├── storage/          # Database layer (SQLite + ORM)
│   │   │   ├── __init__.py
│   │   │   ├── database.py
│   │   │   └── migrations/   # Alembic or raw SQL scripts
│   │   ├── services/         # Business logic
│   │   │   ├── ingestion.py
│   │   │   ├── normalizer.py
│   │   │   ├── simulator.py
│   │   │   ├── detection_engine.py
│   │   │   ├── ai_explainer.py
│   │   │   └── security.py
│   │   ├── api/              # API routes
│   │   │   ├── __init__.py
│   │   │   ├── routers/       # FastAPI routers
│   │   │   │   ├── telemetry.py
│   │   │   │   ├── simulation.py
│   │   │   │   ├── pipelines.py
│   │   │   │   ├── incidents.py
│   │   │   │   ├── dashboard.py
│   │   │   │   └── collectors.py
│   │   │   └── dependencies.py
│   │   └── tests/            # Unit / integration tests
│   │       ├── conftest.py
│   │       └── test_* .py
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── .env.example
│   ├── requirements.txt
│   └── README.md
├── frontend/                 # React + Vite + Tailwind
│   ├── src/                 # React components, pages, hooks
│   ├── public/
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   └── README.md
├── tests/                    # E2E and system tests (Cypress / Playwright)
│   ├── e2e/
│   ├── integration/
│   └── fixtures/
├── scripts/                  # Utility scripts (vector migration, data seeding)
│   ├── vector_setup.sh
│   ├── seed_data.py
│   └── deploy.sh
└── docs/                     # Design docs, diagrams, API specs
    ├── architecture.md
    ├── data-models.md
    ├── database-schema.md
    ├── api-specs.md
    └── detection-specs.md
```

### Layered Architecture

1. **Data Layer** – SQLite with SQLAlchemy or plain `sqlite3`. All tables are defined in `backend/app/storage/database.py` and migrations in `migrations/`.
2. **Service Layer** – Business logic, orchestration, and pure functions.
3. **API Layer** – FastAPI routers exposing the contract defined in `api-specs.md`.
4. **Ingestion & Normalization** – `ingestion.py` pulls raw metrics from Vector or Simulator, `normalizer.py` converts to `TelemetryBatch`.
5. **Detection Engine** – `detection_engine.py` runs the 10 detection algorithms and emits `Incident` objects.
6. **AI Explainer** – `ai_explainer.py` calls Groq and returns a `RootCauseExplanation`.
7. **Security** – `security.py` implements UUIDv4 auth, rate‑limiting, and input validation.
8. **Frontend** – React app consumes `/api/v1/*` endpoints, renders dashboards.

---

## 2. Data Models (Pydantic)

### a. TelemetryBatch
```python
class TelemetryBatch(BaseModel):
    batch_id: UUID
    ingestion_time: datetime
    events: List[TelemetryEvent]
    source: str
    source_id: str
    metadata: Optional[Dict[str, Any]] = None
```

### b. TelemetryEvent
```python
class TelemetryEvent(BaseModel):
    event_id: UUID
    stage: str  # one of PipelineStage names
    timestamp: datetime
    payload: Dict[str, Any]
    status: Literal['received', 'processed', 'failed', 'filtered', 'dead_letter']
    error: Optional[str] = None
```

### c. PipelineStage
```python
class PipelineStage(BaseModel):
    name: str  # e.g., 'collector', 'transmitter', 'processor', 'storage'
    description: Optional[str] = None
```

### d. Pipeline
```python
class Pipeline(BaseModel):
    id: UUID
    name: str
    stages: List[PipelineStage]
    created_at: datetime
    updated_at: datetime
```

### e. Incident
```python
class Incident(BaseModel):
    id: UUID
    pipeline_id: UUID
    batch_id: UUID
    detected_at: datetime
    status: Literal['open', 'closed', 'in_progress']
    evidence: List[DetectionEvidence]
    explanation: Optional[RootCauseExplanation] = None
    priority: Literal['low', 'medium', 'high', 'critical']
    created_by: Optional[str] = None
```

### f. DetectionEvidence
```python
class DetectionEvidence(BaseModel):
    id: UUID
    incident_id: UUID
    type: Literal[
        'collection_loss',
        'transmission_loss',
        'processing_loss',
        'intentional_filtering',
        'processing_delay',
        'dead_letter',
        'duplicate_inflation',
        'counter_reset',
        'out_of_order',
        'multi_stage_loss',
    ]
    description: str
    metrics: Dict[str, Any]
    timestamp: datetime
```

### g. RootCauseExplanation
```python
class RootCauseExplanation(BaseModel):
    id: UUID
    incident_id: UUID
    title: str
    body: str
    confidence: float  # 0.0 – 1.0
    evidence_ids: List[UUID]
    created_at: datetime
```

### h. Collector
```python
class Collector(BaseModel):
    id: UUID
    name: str
    type: Literal['synthetic', 'vector']
    host: str
    port: int
    metrics_endpoint: str
    last_seen: Optional[datetime] = None
```

### i. SimulationScenario
```python
class SimulationScenario(BaseModel):
    name: str
    description: str
    stages: List[PipelineStage]
    loss_patterns: Dict[str, Any]  # e.g., {'collector': 0.1, 'transmitter': 0.05}
    intentional_filter: Optional[bool] = False
    delay: Optional[int] = None  # ms
    duplicate_rate: Optional[float] = None
    out_of_order: Optional[bool] = False
    dead_letter_rate: Optional[float] = None  # 0.0-1.0; simulator control only
    counter_reset: Optional[bool] = False  # simulator control only
```

> **Simulator controls (A20/A21):** `dead_letter_rate` and `counter_reset` are optional simulator generation controls. They are **not** required fields for real Vector telemetry — Vector-sourced batches carry emitted `dead_letter` events/counters and cumulative counters, and detection reconciles from those, never from scenario fields.

---

## 3. Database Schema (SQLite)

| Table | Columns | Notes |
|-------|---------|-------|
| **pipelines** | id (PK), name, stage_order (JSON), created_at, updated_at | Stage names stored as JSON array for flexibility |
| **pipeline_stages** | id (PK), pipeline_id (FK), name, description, order_index |
| **telemetry_batches** | id (PK), ingestion_time, source, source_id, metadata (JSON) |
| **telemetry_events** | id (PK), batch_id (FK), stage, timestamp, status, error, payload (JSON) |
| **incidents** | id (PK), pipeline_id (FK), batch_id (FK), detected_at, status, priority, created_by |
| **detection_evidence** | id (PK), incident_id (FK), type, description, metrics (JSON), timestamp |
| **rootcause_explanations** | id (PK), incident_id (FK), title, body, confidence, evidence_ids (JSON), created_at |
| **collectors** | id (PK), name, type, host, port, metrics_endpoint, last_seen |

### Relationships
- `pipeline_stages.pipeline_id` → `pipelines.id`
- `telemetry_events.batch_id` → `telemetry_batches.id`
- `incidents.pipeline_id` → `pipelines.id`
- `incidents.batch_id` → `telemetry_batches.id`
- `detection_evidence.incident_id` → `incidents.id`
- `rootcause_explanations.incident_id` → `incidents.id`

### Indexes
- `telemetry_batches.ingestion_time` (for time‑range queries)
- `telemetry_events.stage` + `timestamp` (for per‑stage analytics)
- `incidents.detected_at` (for recent incident listing)
- `rootcause_explanations.created_at` (for dashboard aggregation)

### Retention Strategy
- **Incidents**: Retain 90 days, then soft‑delete (status=archived)
- **Telemetry Events**: Retain 30 days; older rows are purged via cron
- **Batch Metadata**: Retain 90 days
- **Collector Health**: Retain 7 days

---

## 4. Vector Integration (Planned MVP Component)

Vector integration is a core planned component of our MVP. The synthetic simulator is built first (Phase 2) to validate all 10 detection scenarios; one real Vector collector is integrated afterward (Phase 5) and feeds the **same** ingestion/normalization pipeline.

### 4.1 Vector's observability surfaces (what to scrape — and what NOT to assume)

Three distinct surfaces exist. They must not be confused:

| Surface | What it is | Default | Enabled? | LogGuard use |
|---------|-----------|---------|----------|--------------|
| **Observability API** (`api` config block) | Runtime REST API to inspect/control a running Vector: `/`, `/metrics`, `/health`, `/config`, `/graph`, `/components`, `/component/:id/telemetry`, etc. | address `127.0.0.1:8686` | **Disabled by default** — must be set explicitly with `api = { enabled = true }` | Optional. When enabled, used for `/health` and per-component `/component/:id/telemetry` to enrich incident evidence. |
| **Prometheus exporter** (`prometheus_exporter` sink) | A Vector **sink type** that serves Vector's internal component telemetry in Prometheus text format. | address `127.0.0.1:9598` (subject to configuration) | Enabled when the sink is defined in `vector.toml` | **Primary telemetry source.** LogGuard scrapes this endpoint to read real received/sent/errored counters. |
| **Vector internal metrics** (the data, not a port) | Vector's own per-component counters/gauges (`event_received`, `event_sent`, `event_errored`, `health`, `buffer_usage`, …) labelled `component_kind`, `component_type`, `component_id`. | — | n/a | The actual numbers consumed by #1 (`/metrics`) and #2 (Prometheus exporter). |

**Port corrections (do not assume):**
- `8686` is the **observability API** default address, **not** an HTTP data-ingestion source, and the API is **off unless explicitly enabled**.
- `9598` is the **default Prometheus exporter address** (configurable). Do **not** assume `9090` — `9090` is Prometheus server's own default and is **not** a Vector default.
- The application's HTTP *source* that Vector forwards from uses an app-chosen port (e.g. `9000`); it is a LogGuard/Vector source port, unrelated to the observability surfaces above.

### 4.2 Local Vector setup (reference `vector.toml`)

```toml
# Observability API — DISABLED by default; enable explicitly for /health + component telemetry.
[api]
enabled = true
address = "0.0.0.0:8686"

# HTTP source — the application/agent POSTs raw log events to Vector (app-chosen port).
[sources.in]
type = "http"
address = "0.0.0.0:9000"

# Prometheus exporter — exposes Vector's internal component metrics (default 9598, configurable).
[sinks.export]
type = "prometheus_exporter"
inputs = ["in"]
address = "0.0.0.0:9598"
```

Run (expose only the ports you actually need):
```bash
docker run -d \
  -p 9598:9598 \
  -p 8686:8686 \
  -v $(pwd)/vector.toml:/etc/vector/vector.toml \
  timberio/vector:latest-alpine
```

### 4.3 Actual integration approach LogGuard will use

1. **Scrape the Prometheus exporter** at `http://<vector-host>:9598/` (Prometheus text format) on a short interval.
2. **Parse component counters** and map Vector components to LogGuard pipeline stages (best-effort mapping — see limitation below):
   - source component `in` → `event_received_total` → **collector** stage count
   - intermediate `transform` components → `event_sent_total` → **transmitter** / **processor** stages (only if such transforms are configured)
   - sink component `out` → `event_sent_total` / `event_errored_total` → **storage** delivered count and **dead-letter** / loss count
3. **Disappearance = received − (delivered + errored)** across the pipeline. The normalizer converts these counters into `TelemetryBatch`/`TelemetryEvent` records and hands them to the detection engine, exactly as it does for simulator output.
4. **Optional enrichment** — if `api.enabled = true`, also poll `http://<vector-host>:8686/health` and `GET /component/:id/telemetry` to attach health/latency detail to incidents. This is not required for the minimal demo.

### 4.4 Limitations of aggregate Vector metrics
- Vector counters are **per-component aggregates**; they do not carry per-event payloads or monotonic per-event timestamps. Detection must therefore operate on **counter deltas** between scrapes, not on individual events.
- Vector exposes counters only for **components it actually runs**. If LogGuard's logical pipeline has more stages than Vector has components, the missing stages are not directly observable and must be supplied by the simulator or inferred — do not fabricate them from Vector data.
- Clock drift between scrape times affects delta accuracy; keep the scrape interval stable and store the scrape timestamp with each batch.

---

## 5. AI Explanation Contract (Groq)

### Input
```json
{
  "incident_id": "<uuid>",
  "evidence": [
    {
      "type": "collection_loss",
      "metrics": {"collected": 950, "expected": 1000}
    },
    ...
  ],
  "pipeline": {
    "name": "Example Pipeline",
    "stages": ["collector", "transmitter", "processor", "storage"]
  }
}
```

### Output
```json
{
  "title": "Possible Back‑pressure at Transmitter",
  "body": "The transmitter received 950 of 1000 events, indicating a 5% loss. This could be due ...",
  "confidence": 0.82,
  "references": ["https://docs.vector.dev/guide/backpressure"]
}
```

### Constraints
- The AI must not fabricate counts or claims. It must only reason from provided evidence.
- If no evidence, return a generic explanation: "No anomalies detected."
- Deterministic fallback: if Groq fails, return a pre‑defined explanation with confidence 0.5.
- Rate‑limit: 5 prompts/min.

---

## 6. Security Model & Prioritization Distinction

### GitShield vs. LogGuard Prioritization
- **GitShield Vulnerability Prioritization**: Focuses on static code analysis, CVSS scores, exploitability, and dependency vulnerabilities in software source code.
- **LogGuard Incident Prioritization**: Focuses on operational telemetry loss, volume of missing events, pipeline stage criticality, and whether the loss is permanent vs. pending, intentionally filtered, or routed to a dead-letter queue. **Do not merge these domains.** LogGuard incidents are prioritized by:
  - **Critical**: Unexplained permanent loss >=10% in core storage or transmission stages.
  - **High**: Permanent loss >5% (percentage path) or high dead-letter volume (dead-letter share >10%).
  - **Medium**: Intentional filtering spikes (filtered share >10%), processing delays exceeding SLA, dead-letter events present (share <=10%), or low-volume absolute-path loss triggers.
  - **Low**: Intentional filtering at or below the spike threshold, out-of-order events, duplicate inflation, or minor counter resets.

### Security Controls
| Concern | Mitigation |
|---------|------------|
| **API Authentication** | UUIDv4-based `X‑API‑KEY` header. Keys stored in environment, not committed. |
| **Input Validation** | Pydantic schemas; strict field types; length limits; regex for identifiers. |
| **Secret Handling** | Secrets never logged. Use `logging.Filter` to redact. |
| **Rate Limiting** | Token bucket per IP: 60 req/min for POST, 120 req/min for GET. |
| **Error Messages** | Generic 400/401/403 responses. No stack traces. |
| **Log Privacy** | Exclude request bodies from logs. Only log headers and status. |
| **Prompt‑Injection** | AI prompts are sanitized; user input is never injected into the prompt verbatim. |

---

## 7. Four‑Person Ownership & Parallel Contracts

To enable frontend and AI development without waiting for the complete detection engine, we define strict **Shared Contracts** (`TelemetryBatch` and `Incident` JSON schemas) frozen in Phase 1. Frontend mocks responses using these schemas, and AI development uses static evidence payloads.

| Role | Person | Key Deliverables | Dependencies |
|------|--------|-----------------|--------------|
| **1. Ingestion & Normalizer** | *Person 1* | `ingestion.py`, `normalizer.py`, Vector setup scripts, Simulator | API contract, DB schema |
| **2. Detection Engine** | *Person 2* | `detection_engine.py`, detection specs, 10 algorithms | Normalizer output, DB storage |
| **3. AI Explainer & Security** | *Person 3* | `ai_explainer.py`, security modules, rate limiter, prompts | Detection evidence contracts |
| **4. Frontend & Integration** | *Person 4* | React app, API consumer, E2E tests, Mock fixtures | Shared telemetry & incident contracts |

- **Integration Points**
  - Ingestion outputs `TelemetryBatch` → Normalizer → DB.
  - Normalizer stores events → Detection Engine reads events → emits `Incident`.
  - Detection Engine writes evidence → AI Explainer consumes evidence → writes explanation.
  - Frontend consumes `/api/v1/...` endpoints to display dashboards.
  - All layers use the same DB schema and shared Pydantic models.

---

## 8. Acceptance Checklist

- [ ] Pipeline with five stages defined and persisted.
- [ ] Three simulated disappearance scenarios (e.g., collector loss, intentional filtering, processing delay).
- [ ] Detection engine identifies suspicious transition correctly.
- [ ] No false loss alert for intentional filtering or pending records.
- [ ] AI explanation is generated and stored.
- [ ] Incident persists in DB.
- [ ] Dashboard visualizes incident summary and root cause.
- [ ] One real Vector collector integration verified.

---

## 9. Next Steps

- Finalise Pydantic models in `backend/app/models`.
- Create migration scripts for the tables.
- Implement ingestion and normalizer skeletons to fetch Vector metrics.
- Write detection engine skeleton with hooks for each algorithm.
- Stub AI explainer with Groq client.
- Set up React components for incident list and dashboard.
- Prepare test data for the three scenarios.

---

*This blueprint is the foundation for the 48‑hour hackathon. All team members should reference these specifications to maintain consistency and avoid interface mismatches.*