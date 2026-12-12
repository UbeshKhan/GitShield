# LogGuard Launch Preparation

This document contains the implementation sequence prompts and the final launch readiness checklist for the LogGuard hackathon.

## 1. Implementation Sequence Prompts

### Prompt 1: Backend Foundation and Shared Contracts
**Goal**: Initialize the FastAPI project with core Pydantic models and shared JSON contracts.
- **Tasks**:
  - Setup `backend/app/config.py` for settings.
  - Implement `backend/app/models/` using schemas from `LOGGUARD_IMPLEMENTATION_BLUEPRINT.md`.
  - Create a `/api/v1/health` endpoint.
  - Setup `tests/conftest.py` for pytest.
- **Acceptance Criteria**:
  - `pydantic` models validate example payloads from `LOGGUARD_API_CONTRACTS.md`.
  - Health check returns 200 OK.
  - No database or logic yet—just structure and schemas.

### Prompt 2: Telemetry Normalizer and Simulator
**Goal**: Build the synthetic data generator and canonical normalizer.
- **Tasks**:
  - Implement `backend/app/ingestion/normalizer.py`.
  - Implement `backend/app/services/simulator.py` supporting scenarios S1–S10.
  - Create `POST /api/v1/simulations/run` (mocked storage).
- **Acceptance Criteria**:
  - Simulator generates `TelemetryBatch` objects for all 10 scenarios.
  - Normalizer correctly parses synthetic batches into `TelemetryEvent` lists.
  - Unit tests verify scenario data consistency (e.g., S1 has 10% loss).

### Prompt 3: Detection and Reconciliation Engine
**Goal**: Implement the core logic for identifying discrepancies.
- **Tasks**:
  - Implement `backend/app/detection/engine.py`.
  - Implement all 10 algorithms from `LOGGUARD_DETECTION_SPEC.md`.
  - Incorporate configurable thresholds and false-positive checks (filtered/pending).
- **Acceptance Criteria**:
  - Engine identifies the correct `EvidenceType` for every simulator scenario.
  - Reconciliation logic correctly calculates deltas between stages.
  - Tests verify that `ABSOLUTE_LOSS_LIMIT` prevents false positives in low-volume batches.

### Prompt 4: Incident Storage and APIs
**Goal**: Persist detections and expose them via REST.
- **Tasks**:
  - Setup SQLite storage in `backend/app/storage/database.py`.
  - Implement CRUD for Pipelines and Incidents.
  - Implement `GET /api/v1/incidents` and `GET /api/v1/pipelines`.
- **Acceptance Criteria**:
  - Incidents detected by the engine are saved to the database.
  - API returns incidents with associated evidence.
  - Database schema matches the blueprint.

### Prompt 5: AI Explanation Engine
**Goal**: Integrate Groq for root-cause analysis.
- **Tasks**:
  - Implement `backend/app/intelligence/ai_explainer.py`.
  - Create the Groq prompt template using structured evidence.
  - Implement `POST /api/v1/incidents/{id}/explain`.
  - Add deterministic fallback for API failures.
- **Acceptance Criteria**:
  - AI returns a JSON explanation with title, body, and confidence.
  - No "hallucinated" counts—only uses provided evidence.
  - Fallback triggers if API key is missing or rate-limited.

### Prompt 6: Dashboard
**Goal**: Build the React frontend.
- **Tasks**:
  - Initialize Vite + React + Tailwind in `frontend/`.
  - Build `Dashboard` page with Recharts (loss trends).
  - Build `IncidentList` and `IncidentDetail` components.
- **Acceptance Criteria**:
  - Dashboard fetches and displays data from backend APIs.
  - Incident priority is visually distinguished (Critical/High/Med/Low).
  - Simulator can be triggered from the UI.

### Prompt 7: Vector Collector Integration
**Goal**: Connect to a real Vector instance.
- **Tasks**:
  - Create `deployment/vector/vector.toml` with HTTP source and Prometheus sink.
  - Implement Vector scraper in `backend/app/ingestion/vector_scraper.py`.
  - Map Vector counters to pipeline stages.
- **Acceptance Criteria**:
  - Backend scrapes metrics from port 9598 (Vector Prometheus exporter; 8686 is the observability API, disabled by default — see blueprint §4.1).
  - Real metrics flow through the same normalizer as the simulator.
  - Live demo shows Vector metrics appearing in the dashboard.

### Prompt 8: Full Integration Testing
**Goal**: End-to-end verification.
- **Tasks**:
  - Write E2E tests in `tests/`.
  - Run full flow: Simulation -> Detection -> AI -> DB -> Dashboard.
- **Acceptance Criteria**:
  - 100% pass rate for integration tests.
  - All 10 scenarios verified end-to-end.

### Prompt 9: Docker Deployment and Live Demo
**Goal**: Final packaging.
- **Tasks**:
  - Create `Dockerfile` and `docker-compose.yml`.
  - Script the demo walkthrough.
- **Acceptance Criteria**:
  - `docker-compose up` starts backend, frontend, and Vector.
  - System is accessible at localhost.

---

## 2. Dependencies and Installation Requirements

### Backend (Python 3.12+)
```bash
pip install fastapi uvicorn pydantic pydantic-settings sqlalchemy groq python-dotenv httpx slowapi pytest pytest-asyncio
```

### Frontend (Node 20+)
```bash
cd frontend
npm install axios recharts lucide-react tailwindcss postcss autoprefixer
npx tailwindcss init -p
```

### Infrastructure
- Docker & Docker Compose
- Vector (timberio/vector:latest-alpine)

---

## 3. Git Initialization Checklist (Official Start Only)

1. **Navigate**: `cd c:\Projects\logguard`
2. **Initialize**: `git init`
3. **Ignore**: Create `.gitignore`
   ```text
   __pycache__/
   .venv/
   .env
   *.db
   node_modules/
   dist/
   .DS_Store
   ```
4. **Commit**:
   ```bash
   git add .
   git commit -m "chore: initial workspace and documentation"
   ```
5. **Branch**: `git checkout -b main`

---

## 4. Final Readiness Status
- **Documentation**: VERIFIED (Blueprint, API, Detection, Plan).
- **Workspace**: PREPARED (Empty directory structure at `c:\Projects\logguard`).
- **Isolation**: CONFIRMED (Separate from GitShield).
- **First Prompt**: READY.
- **Coding Window**: Starts Dec 11, 6 PM IST.

**DO NOT START CODING UNTIL THE WINDOW OPENS.**
