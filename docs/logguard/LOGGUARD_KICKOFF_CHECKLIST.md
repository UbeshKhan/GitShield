# LogGuard Implementation Kickoff Checklist

**Status:** Documentation frozen. This checklist is the execution order for the official
hackathon window (starts **December 11, 2026, 6 PM IST**). Nothing here introduces new
features; every item traces to `LOGGUARD_IMPLEMENTATION_BLUEPRINT.md`,
`LOGGUARD_API_CONTRACTS.md`, `LOGGUARD_DETECTION_SPEC.md`,
`LOGGUARD_48H_EXECUTION_PLAN.md`, or `LOGGUARD_CONTRACT_TEST_MATRIX.md`.
**Do not start coding, init Git, or commit until the window opens.**

Team references: **Person 1–4** only.

---

## 1. Repository Initialization (Official Start Only)

Run in this order at Hour 0. Workspace: `C:\Projects\logguard` (confirmed: empty
directory structure, no `.git` yet, separate from GitShield).

```powershell
cd C:\Projects\logguard
git init
git branch -M main
```

1. **Create `.gitignore`** before the first `git add`:
   ```text
   __pycache__/
   .venv/
   .env
   *.db
   node_modules/
   dist/
   .DS_Store
   ```
2. **Create `.env.example`** (never commit `.env`): `API_AUTH_KEY` (UUIDv4),
   `GROQ_API_KEY`, threshold overrides (`LOSS_THRESHOLD_PCT`, `MIN_VOLUME_THRESHOLD`,
   `ABSOLUTE_LOSS_LIMIT`, `FILTER_THRESHOLD_PCT`, `DELAY_THRESHOLD_MS`,
   `DUP_THRESHOLD_PCT`).
3. **First commit** (docs + empty structure only):
   ```powershell
   git add .
   git commit -m "chore: initial workspace and frozen documentation"
   ```
4. **Branching rule for the 48h:** work on `main` for the foundation hour; after that,
   one short-lived branch per person (`p1/ingestion`, `p2/detection`, `p3/ai-security`,
   `p4/frontend`), merged at each checkpoint in §5. No long-lived feature branches —
   the critical path is too short.
5. **Toolchain floors (minimum major/minor — not exact pins):** harmless patch
   differences do **not** block. Floors: Python ≥ 3.13, Node ≥ 24, Docker ≥ 29, Git ≥ 2.50.
   Verified pre-launch values (Python 3.13.14, Node v24.20.0, Docker 29.9.2, Git 2.56.0)
   all satisfy the floors. Re-run `python --version`, `node --version`,
   `docker --version`, `git --version` once and compare to the floors, not exact strings.
6. **Pinned Python dependencies (no unpinned installs on any machine):** create
   `backend/requirements.txt` with the Python-3.13-compatible pinned set (see §7), then
   `python -m pip install -r requirements.txt` and lock with
   `python -m pip freeze > requirements.lock.txt`. Alembic is required here per matrix A2.

> ✅ Corrected: Launch Prep Prompt 7 now reads port **9598**. Blueprint §4.1 governs:
> **9598** is the Vector Prometheus exporter default; **8686** is the observability
> API (disabled by default); 9090 is not a Vector port.

---

## 2. First-Day Tasks in Dependency Order (Hours 0–12)

Times follow the 48H plan. A task starts only when its dependency gate passes.

### Hour 0–1 — Repo + skeleton (All)
- [ ] §1 initialization complete; first commit pushed to the team remote (if used).
- [ ] **Backend skeleton (Person 3 creates app entry):** `backend/app/main.py` +
      `config.py` + a **health router** (`GET /api/v1/health` → 200, empty envelope) and
      empty `__init__.py` packages. **Person 1** creates `models/`, `storage/`,
      `ingestion/` package `__init__.py` only; **Person 2** creates `detection/`
      package `__init__.py` only. Each person touches only their own package → no overwrites.
- [ ] **Frontend skeleton (Person 4), strict order:** (1) scaffold Vite **first** in the
      empty `frontend/` dir; (2) `npm install` base deps; (3) install runtime deps
      (`axios`, `recharts`, `lucide-react`); (4) install **Tailwind v4** via
      `@tailwindcss/vite` and register the plugin in `vite.config.ts` with
      `@import "tailwindcss";` in CSS. Do **not** use `npx tailwindcss init -p`
      (removed in v4) and do **not** install packages before scaffolding.
- [ ] `docker-compose.yml` stub: backend + frontend services defined (ports only).
- **Gate:** `git status` clean; backend starts and `GET /api/v1/health` returns 200;
  frontend `npm run build` exits 0.

### Hour 1–2 — Shared models (Person 1 + Person 2) — FROZEN CONTRACTS
- [ ] Implement the **nine** Pydantic model classes (eight headline + supporting
      `PipelineStage`) exactly as matrix §1: `PipelineStage`, `TelemetryEvent`,
      `TelemetryBatch`, `Pipeline`, `DetectionEvidence`, `RootCauseExplanation`,
      `Incident`, `Collector`, `SimulationScenario` (the last two including
      `dead_letter_rate` and `counter_reset`).
- [ ] Validate against the API-contract example payloads (matrix TC-MODEL-01…14).
- **Gate:** example payloads validate; models committed. **After this gate, model
  changes require all four people (§4).**

### Hour 2–3 — Storage (Person 1)
- [ ] SQLite schema per blueprint §3; **Alembic** migrations (matrix A2).
- [ ] Tables: `pipelines`, `pipeline_stages`, `telemetry_batches`, `telemetry_events`,
      `incidents`, `detection_evidence`, `rootcause_explanations`, `collectors`.
- **Gate:** fresh DB migrates up/down cleanly.

### Hour 3–4 — API skeleton (Person 3)
- [ ] FastAPI app with all 10 routers from the API contracts (stubs returning the
      documented envelope shapes); `/api/v1/health` returns 200.
- [ ] UUID `X-API-KEY` dependency wired (401 missing / 403 invalid) — no HMAC.
- **Gate:** every endpoint responds (even if stubbed); auth errors match matrix §4.

### Hour 4–6 — Ingestion + normalizer (Person 1)
- [ ] `POST /telemetry/batches` accepts a batch, normalizes events, persists them.
- [ ] Normalizer converts simulator/Vector-shaped input into `TelemetryEvent` +
      `metadata.stage_counts` (the authoritative counts for detection).
- **Milestone 1 (Hour 6):** ingestion pipeline working, contracts frozen.

### Hour 6–12 — Simulator (Person 1, validation with Person 2)
- [ ] `simulator.py`: base generation → loss patterns, filtering, delay, dead-letter,
      duplicates, out-of-order, counter reset (matrix §3 fixtures as the spec).
- [ ] All 10 scenarios S1–S10 + Normal baseline generate correct `TelemetryBatch`s.
- [ ] Scenario unit tests pass (counts match matrix §3 expected stage counts).
- **Milestone 2 (Hour 12):** 10 scenarios generate correct batches. **This gate
  unlocks §6 items.**

### Parallel from Hour 1 (no waiting)
- **Person 4:** frontend against matrix §3/§4 mock fixtures (incident list, dashboard
  summary, pipeline health incl. A23 `unknown` state).
- **Person 3:** AI explainer against static evidence payloads + deterministic fallback;
  security module (auth, rate limits 60 POST / 120 GET per min, validation).

---

## 3. File Ownership

One owner per file; others propose changes via the owner. Paths follow the prepared
workspace (`backend/app/{api,ingestion,detection,intelligence,storage,models}`,
`frontend/src/{components,pages,services}`, `tests/`, `deployment/vector/`).

| Area | Owner | Files |
|---|---|---|
| Shared models | Person 1 + Person 2 (joint) | `backend/app/models/*.py` |
| Config / settings | Person 1 | `backend/app/config.py`, `.env.example` |
| Ingestion + normalizer | Person 1 | `backend/app/ingestion/*.py` |
| Simulator | Person 1 | `backend/app/ingestion/simulator.py` (or `services/simulator.py` per blueprint layout — pick one at Hour 1, record it here) |
| Vector | Person 1 | `deployment/vector/vector.toml`, `backend/app/ingestion/vector_scraper.py` |
| Storage / migrations | Person 1 | `backend/app/storage/*.py`, Alembic env |
| Detection engine | Person 2 | `backend/app/detection/*.py` |
| Detection tests | Person 2 | `tests/` detection cases (matrix TC-DET-*) |
| AI explainer | Person 3 | `backend/app/intelligence/*.py` |
| Security / auth / rate limit | Person 3 | `backend/app/api/dependencies.py`, security module |
| API routers | Person 3 (backend) | `backend/app/api/*.py` |
| Frontend | Person 4 | `frontend/src/**` |
| E2E / integration tests | Person 4 | `tests/e2e/`, `tests/integration/` |
| Deployment | Person 4 (compose) + Person 1 (Vector service) | `docker-compose.yml`, `Dockerfile(s)` |

**Merge rule:** the file owner merges their area; shared-model changes (§4) need
explicit sign-off from all four before merge.

---

## 4. Shared Contracts — Do Not Change Independently

Changing any of these unilaterally breaks a teammate's parallel work. Freeze =
change only by team agreement, same commit updates the matrix + affected docs.

1. **The nine Pydantic model classes** (matrix §1: eight headline + supporting
   `PipelineStage`) — field names, types, Literals,
   required/optional, defaults. Includes `SimulationScenario.dead_letter_rate`
   (default `None`) and `counter_reset` (default `False`).
2. **`TelemetryBatch` / `Incident` JSON shapes** — the Phase-1 frozen contracts the
   frontend mocks and the AI explainer consumes.
3. **API surface** — the 10 endpoints, methods, status codes (incl. 409), and the
   error envelope `{detail, status, timestamp}` (matrix §4).
4. **Auth model** — `X-API-KEY` UUIDv4; GET public, POST keyed; 401 vs 403 split.
5. **Detection semantics** — thresholds + defaults, strict-`>` comparisons,
   `ABSOLUTE_LOSS_LIMIT=5` (fires at ≥6), unexplained-loss formula
   (`raw − filtered − dead_letter − pending`), severity table (matrix §2).
6. **`DetectionEvidence.metrics` required keys per type** (matrix §1.6) — the AI
   explainer and frontend render against these.
7. **DB schema** (blueprint §3) — table/column names; Alembic is the only migration path.
8. **Vector integration points** — scrape the Prometheus exporter (default 9598);
   8686 is the optional observability API, disabled by default; never assume 9090.
9. **Timestamp format** — ISO 8601 UTC, millisecond precision, everywhere.

---

## 5. Integration Checkpoints & Acceptance Criteria

| Checkpoint | When | Who | Acceptance criteria |
|---|---|---|---|
| CP-1 Contracts frozen | Hour 2 | P1+P2, all review | Matrix TC-MODEL cases pass; example payloads from API contracts validate against the models; models committed. |
| CP-2 Ingestion live | Hour 6 | P1, P3 verifies | `POST /telemetry/batches` persists a batch; `GET /pipelines/{id}/health` returns `unknown` before first batch, `healthy` after (A23); auth 401/403 correct. **Milestone 1.** |
| CP-3 Simulator validated | Hour 12 | P1+P2 | All 11 fixtures (Normal + S1–S10) generate batches whose stage counts match matrix §3 exactly. **Milestone 2 — unlocks §6.** |
| CP-4 Detection verified | Hour 24 | P2+P1 | TC-DET-00…10, LV1/LV2, P-1 pass: correct evidence type + priority per scenario; no false positives on filtering/DLQ/pending; threshold overrides proven (TC-DET-THRESH*). Incidents + evidence persisted. **Milestone 3.** |
| CP-5 AI + security | Hour 34 | P3+P2 | `POST /incidents/{id}/explain` returns/stores a `RootCauseExplanation` (confidence 0.0–1.0, valid `evidence_ids`); deterministic fallback on provider failure; rate limits + 409-on-duplicate verified (TC-API-11/12/15). **Milestone 4.** |
| CP-6 Frontend live | Hour 42 | P4+P3 | Dashboard + incident list/detail render **live** API data (no mocks); simulator trigger works from UI; empty-pipeline `unknown` state displays correctly. |
| CP-7 Vector verified | Hour 46 | P1+P4 | Real Vector container scraped via Prometheus exporter (9598) through the **same** normalizer; live metrics/incident visible in dashboard. **Milestone 5.** |
| CP-8 Demo-ready | Hour 48 | All | Full suite green (TC-MODEL/DET/API); `docker-compose up` starts backend+frontend+Vector; scripted demo runs S1→S2→S3→Vector end-to-end. **Milestone 6.** |

**Slip rule:** if a checkpoint slips >2h, cut scope from the demo script (not from
correctness): drop live-AI in the demo (show fallback), reduce displayed scenarios —
never weaken a detection assertion or a frozen contract to catch up.

---

## 6. Blocked Until Ingestion + Simulator Tests Pass (CP-3)

Do not start these before Milestone 2 — they consume simulator/normalizer output and
would otherwise be built against guesses:

1. **Detection engine implementation** (Person 2) — algorithms 1–10 against real
   simulator batches. *Allowed before CP-3:* skeleton + threshold config plumbing only.
2. **Incident/evidence persistence wiring** — needs normalized events + evidence shapes
   flowing end-to-end (storage schema itself is Hour 2–3, not blocked).
3. **AI explainer integration with the engine** — static-payload development is fine
   earlier; live wiring waits for real `DetectionEvidence` (CP-4).
4. **Frontend live-API hookup** — mock-first is the plan; switching mocks to live
   endpoints waits for CP-2/CP-4 data (Person 4 starts live hookup at CP-6).
5. **Vector scraper** (Person 1, Phase 5) — explicitly after simulator validation;
   the normalizer must already handle simulator batches identically.
6. **E2E tests** (Person 4) — scenario-driven E2E needs CP-3 fixtures; unit/contract
   tests (TC-MODEL) are not blocked.

---

## 7. Hour-0 Command Card (copy at kickoff)

> All PowerShell. Working directory shown before each block. Full owner-assigned
> step-by-step in the kickoff handoff; this is the compact card.

**1. Git + ignore + env template** — Person 1 · cwd `C:\Projects\logguard`
```powershell
git init; git branch -M main
@'
__pycache__/
.venv/
.env
*.db
node_modules/
dist/
.DS_Store
'@ | Set-Content .gitignore -Encoding utf8
@'
API_AUTH_KEY=
GROQ_API_KEY=
LOSS_THRESHOLD_PCT=0.05
MIN_VOLUME_THRESHOLD=100
ABSOLUTE_LOSS_LIMIT=5
FILTER_THRESHOLD_PCT=0.10
DELAY_THRESHOLD_MS=200
DUP_THRESHOLD_PCT=0.05
'@ | Set-Content .env.example -Encoding utf8
git add .; git commit -m "chore: initial workspace and frozen documentation"; git status
```
Pass: HEAD = first commit; `git status` reports a clean tree.

**2. Pinned Python deps (Python-3.13-compatible floors; no unpinned installs)** — Person 1 · cwd `C:\Projects\logguard\backend`
```powershell
@'
fastapi==0.115.0
uvicorn[standard]==0.32.0
pydantic==2.10.0
pydantic-settings==2.6.0
sqlalchemy==2.0.35
alembic==1.14.0
groq==1.7.0
python-dotenv==1.0.1
httpx==0.28.0
slowapi==0.1.10
pytest==8.3.0
pytest-asyncio==0.25.0
'@ | Set-Content requirements.txt -Encoding utf8
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip freeze | Set-Content requirements.lock.txt -Encoding utf8
```
Pass: install exits 0 and `requirements.lock.txt` is written. Person 2 + Person 3 repeat
this on their machines so all three venvs are identical.

**3. Frontend — scaffold first, then deps, then Tailwind v4** — Person 4 · cwd `C:\Projects\logguard\frontend`
```powershell
npm create vite@latest . -- --template react
npm install
npm install axios recharts lucide-react
npm install -D tailwindcss @tailwindcss/vite
npm run build
```
Pass: `npm run build` exits 0. Then register the `tailwindcss()` plugin in
`vite.config.ts` and put `@import "tailwindcss";` in `src/index.css` (Tailwind v4 — no
`npx tailwindcss init -p`, no postcss/autoprefixer install).

**4. Backend skeleton + health** — Person 3 (entry + health router); Person 1
(`models/`,`storage/`,`ingestion/` `__init__.py`); Person 2 (`detection/`
`__init__.py`) · cwd `C:\Projects\logguard\backend`
```powershell
.\.venv\Scripts\python.exe -c "import app.main; print('app skeleton OK')"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Pass: server starts; `GET http://127.0.0.1:8000/api/v1/health` returns 200. Stop with `Ctrl+C`.

**5. Nine shared model classes (Person 1 + Person 2)** — order: `PipelineStage` →
`TelemetryEvent` → `TelemetryBatch` → `Pipeline` → `DetectionEvidence` →
`RootCauseExplanation` → `Incident` → `Collector` → `SimulationScenario` ·
cwd `C:\Projects\logguard\backend`
```powershell
.\.venv\Scripts\python.exe -c "from app.models.pipeline import Pipeline, PipelineStage; from app.models.telemetry import TelemetryBatch, TelemetryEvent, SimulationScenario; from app.models.incident import Incident, RootCauseExplanation; from app.models.detection import DetectionEvidence; from app.models.collector import Collector; print('all 9 model classes import OK')"
```
Pass: prints `all 9 model classes import OK`; matrix TC-MODEL-01…14 green (CP-1).

Then: Hour 1–2 models (P1+P2) → Hour 2–3 Alembic (P1) → Hour 3–4 API skeleton (P3) →
Hour 4–6 ingestion (P1) → CP-2. Person 4 keeps scaffolding/building the frontend
against matrix §3/§4 mocks in parallel from Hour 1.

*End of kickoff checklist. Frozen specs govern; this document only sequences them.*
