# LogGuard API Contracts

All API endpoints follow a RESTful design with JSON payloads. Authentication is required via an `X‑API‑KEY` header for write operations. Read operations are public.

## Base URL
```
https://<host>/api/v1
```

## Authentication
- Header: `X‑API‑KEY: <API_KEY>`
- Key is a **UUIDv4** stored in `API_AUTH_KEY` environment variable.
- Missing or incorrect key → **401** or **403**.

## Common Error Responses
```json
{
  "detail": "Error message",
  "status": 400,
  "timestamp": "2026‑12‑10T22:00:00Z"
}
```

### Status Codes
| Code | Meaning |
|------|---------|
| 200 | OK |
| 201 | Created |
| 202 | Accepted (async) |
| 204 | No Content |
| 400 | Validation error |
| 401 | Unauthorized (missing key) |
| 403 | Forbidden (invalid key) |
| 404 | Not found |
| 409 | Conflict (duplicate batch_id; explanation already exists without force) |
| 429 | Too many requests |
| 500 | Internal server error |

---

## Endpoints

### 1. POST `/telemetry/batches`

**Purpose:** Submit a batch of telemetry events.

#### Request
| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `batch_id` | `string(uuid)` | Yes | Client‑generated UUID |
| `ingestion_time` | `datetime` | Yes | ISO 8601 |
| `source` | `string` | Yes | Source name (e.g., `vector`) |
| `source_id` | `string` | Yes | Identifier of the source instance |
| `metadata` | `object` | No | Optional key/value metadata |
| `events` | array of `TelemetryEvent` | Yes | See `TelemetryEvent` below |

#### TelemetryEvent
| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `event_id` | `string(uuid)` | Yes |
| `stage` | `string` | Yes | One of pipeline stage names |
| `timestamp` | `datetime` | Yes |
| `payload` | `object` | Yes |
| `status` | `enum` (`received`,`processed`,`failed`,`filtered`,`dead_letter`) | Yes |
| `error` | `string` | No |

#### Response
```json
{
  "id": "<uuid>",
  "ingestion_time": "2026‑12‑10T22:00:00Z",
  "source": "vector",
  "source_id": "collector-001",
  "count": 1000
}
```

### 2. POST `/simulations/run`

**Purpose:** Execute a simulation scenario.

#### Request
```json
{
  "scenario": {
    "name": "collector_loss",
    "description": "10% events lost at collector",
    "stages": ["collector","transmitter","processor","storage"],
    "loss_patterns": {"collector": 0.1},
    "intentional_filter": false,
    "delay": 0,
    "duplicate_rate": 0,
    "out_of_order": false,
    "dead_letter_rate": null,
    "counter_reset": false
  }
}
```

Optional simulator controls: `dead_letter_rate` (default `null`; fraction 0.0–1.0 of stage events routed to the dead-letter queue) and `counter_reset` (default `false`; reset the stage cumulative counter to 0 mid-run). Both are simulator-only generation controls — not required for real Vector telemetry, which carries emitted events/counters instead (matrix A20/A21).

#### Response
```json
{
  "simulation_id": "<uuid>",
  "start_time": "2026‑12‑10T22:00:00Z",
  "status": "running"
}
```

### 3. GET `/pipelines`

**Purpose:** List all pipelines.

#### Response
```json
[{
  "id": "<uuid>",
  "name": "Example Pipeline",
  "stages": ["collector","transmitter","processor","storage"],
  "created_at": "2026‑12‑10T21:00:00Z",
  "updated_at": "2026‑12‑10T21:30:00Z"
}, ...]
```

### 4. GET `/pipelines/{id}`

**Purpose:** Retrieve a single pipeline.

#### Response
Same as an item from `/pipelines`.

### 5. GET `/pipelines/{id}/health`

**Purpose:** Health status of a pipeline.

#### Response
```json
{
  "pipeline_id": "<uuid>",
  "status": "healthy",
  "last_batch_time": "2026‑12‑10T21:55:00Z",
  "metrics": {
    "collector_events": 1000,
    "transmitter_events": 1000,
    "processor_events": 1000,
    "storage_events": 1000
  }
}
```

A registered pipeline with no batches yet returns 200 with `status: "unknown"`, `last_batch_time: null`, and zeroed per-stage metrics (`<stage>_events: 0`) — never 404 and never `"healthy"` (matrix A23).

### 6. GET `/incidents`

**Purpose:** List incidents.

#### Response
```json
[{
  "id": "<uuid>",
  "pipeline_id": "<uuid>",
  "batch_id": "<uuid>",
  "detected_at": "2026‑12‑10T21:55:00Z",
  "status": "open",
  "priority": "high",
  "summary": "Collector loss detected"
}, ...]
```

### 7. GET `/incidents/{id}`

**Purpose:** Incident detail.

#### Response
```json
{
  "id": "<uuid>",
  "pipeline_id": "<uuid>",
  "batch_id": "<uuid>",
  "detected_at": "2026‑12‑10T21:55:00Z",
  "status": "open",
  "priority": "high",
  "evidence": [
    {
      "id": "<uuid>",
      "type": "collection_loss",
      "description": "5% loss at collector",
      "metrics": {"expected": 1000, "actual": 950},
      "timestamp": "2026‑12‑10T21:55:00Z"
    }
  ],
  "explanation": {
    "id": "<uuid>",
    "title": "Back‑pressure at collector",
    "body": "...",
    "confidence": 0.82,
    "evidence_ids": ["<uuid>"]
  }
}
```

### 8. POST `/incidents/{id}/explain`

**Purpose:** Trigger AI explanation for an incident.

#### Request
```json
{
  "force": true
}
```

#### Response
Same as `explanation` field in incident detail.

### 9. GET `/dashboard/summary`

**Purpose:** Quick summary for dashboard.

#### Response
```json
{
  "total_incidents": 12,
  "open_incidents": 3,
  "high_priority": 1,
  "last_update": "2026‑12‑10T22:00:00Z"
}
```

### 10. GET `/collectors`

**Purpose:** List Vector collectors.

#### Response
```json
[{
  "id": "<uuid>",
  "name": "collector-001",
  "type": "vector",
  "host": "10.0.0.5",
  "metrics_endpoint": "http://10.0.0.5:9598/",
  "api_endpoint": "http://10.0.0.5:8686/",
  "last_seen": "2026-12-10T22:00:00Z"
}, ...]
```

---

## Validation Rules
- UUIDs must be valid RFC 4122.
- Datetimes in ISO 8601 UTC.
- `status` field must be one of the defined enums.
- `priority` must be `low|medium|high|critical`.
- `events` array in `/telemetry/batches` must match declared `count`.
- `scenario.loss_patterns` keys must be subset of pipeline stages.

---

## Rate Limiting
- POST endpoints: 60 req/min per IP.
- GET endpoints: 120 req/min per IP.
- Exceeded → **429** with `Retry-After` header.

---

## Rate‑Limit Implementation
FastAPI middleware using `slowapi` or custom token bucket logic.

---

## Security Response Codes
- 401: Missing `X‑API‑KEY` header.
- 403: Invalid key.
- 400: Validation errors.
- 429: Rate limit exceeded.
- 500: Internal error (generic message, no stack trace).

---

## Future Extensions
- WebSocket for real‑time incident alerts.
- GraphQL endpoint for flexible queries.
- Pagination for `/incidents` and `/pipelines`.
- Export incidents as CSV.

---

*This API spec is the contract the backend and frontend teams will implement during the hackathon.*