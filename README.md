# GitShield

GitShield is an AI-powered GitHub code analysis platform. It connects to a GitHub
repository, analyzes the source code, and produces a detailed, prioritized report
covering bugs, security vulnerabilities, code quality, and dependency issues.

It combines **deterministic static scanners** with **AI agents** (backed by
pluggable LLM providers) so that findings are reproducible and clearly attributed
to either a scanner or an AI.

> [!NOTE]
> GitShield is **one product** with two integrated security capabilities:
> **code security analysis** and **log security (LogGuard)**. The `frontend/`
> directory is a placeholder; the working web UI lives in
> [`Testing Frontend/`](Testing Frontend/), which exposes the **Log Security**
> feature (pipeline health, incidents, security prioritization, and the
> scenario simulator).

---

## Features

- **Repository ingestion** – fetch metadata, branches, and file trees from GitHub
  using a Personal Access Token (public repos work without a token).
- **Bug detection** – surface likely logical errors and suspicious patterns.
- **Security analysis** – detect insecure practices, injection risks, hardcoded
  credentials, and weak cryptography.
- **Code quality** – flag maintainability problems, duplication, and complexity.
- **Dependency analysis** – parse dependency manifests and highlight known issues.
- **AI provider abstraction** – switch between **Gemini**, **Groq**, and a fully
  functional **mock** provider via a single environment variable.
- **Prioritized reports** – deduplicated, severity-ranked findings with
  actionable recommendations, persisted to SQLite and served through an API.
- **Mock mode** – the whole pipeline runs end-to-end with zero API keys, making
  it ideal for development on modest hardware.
- **Log security (LogGuard)** – ingest, normalize, and persist log pipeline
  telemetry; detect missing-log / disappearance incidents and pipeline
  discrepancies; rank incidents by pipeline-stage criticality; explain root
  causes with AI; and run canonical simulator scenarios. Shipped as a
  first-class feature under `backend/app/logguard` with its own mounted
  `/api/v1` LogGuard API surface.

---

## Architecture (high level)

```
GET/POST requests
   |
   v
FastAPI (backend/app/main.py)
   |
   +--> services.analysis_service  (orchestrates the pipeline)
   |        |
   |        v
   |     pipeline: Planner -> (Bugs | Security | Quality) -> Dependencies
   |                -> Findings merge -> Report agent
   |
   +--> llm.factory  (Gemini / Groq / Mock provider)
   +--> github_integration.client  (PyGithub-style HTTP client via httpx)
   +--> storage  (SQLite)
   +--> api.routes (health / github / analysis / reports)
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the full picture.

---

## Log Security (LogGuard)

GitShield ships a **LogGuard** feature for log-integrity security. It is a
first-class capability inside GitShield — not a separate product:

- **Ingestion** – a frozen `TelemetryBatch` envelope (ingest, pipeline,
  stage_counts, events) is normalized and persisted.
- **Detection** – a frozen engine detects missing-log / disappearance
  incidents and cross-stage pipeline discrepancies (simulator + live batches).
- **Security prioritization** – incidents are ranked by pipeline-stage
  criticality (unexplained permanent loss at core storage/transmission stages
  is the highest-impact case).
- **AI explanation** – root-cause explanations grounded in the incident's
  evidence (Groq provider, deterministic fallback).
- **Simulator** – canonical scenarios (normal baseline + loss/discrepancy
  cases) with deterministic, batch-scoped UUID5 event IDs.
- **Collector layer** – Vector collects/transforms log sources and forwards
  properly-formed batches (see [`deployment/vector`](deployment/vector/)).

LogGuard code lives in `backend/app/logguard` (mounted under the same FastAPI
app; routers under `/api/v1`), tests in `backend/tests/logguard`, the UI in
[`Testing Frontend/src/features/log-security`](Testing Frontend/src/features/log-security/),
and its full documentation in
[`docs/logguard/`](docs/logguard/).

> [!TIP]
> Vector runtime validation requires the Docker daemon; the deployment files
> are committed and config-valid but container runtime is not asserted without
> a live daemon.

---


| Concern            | Choice                                             |
| ------------------ | --------------------------------------------------- |
| Language           | Python 3.11+                                        |
| Web framework      | FastAPI + Uvicorn                                   |
| Validation/models  | Pydantic v2 + pydantic-settings                     |
| HTTP client        | httpx (GitHub REST API + LLM providers)             |
| AI providers       | Google Gemini, Groq, and a built-in mock            |
| Persistence        | SQLite (via the standard library)                    |
| Testing            | pytest, pytest-asyncio                              |
| Linting            | ruff                                                  |

---

## Installation

Requires Python 3.11+.

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

# 2. Install runtime + dev dependencies
pip install -r requirements-dev.txt

# 3. Configure your environment
cp .env.example .env
# edit .env (Adaption is the default; add the project's Adaption key)
```

---

## Configuration

All configuration is read from environment variables (optionally via a `.env`
file). See [`.env.example`](.env.example) for the full list.

The most important knob:

```bash
# adaption (default) | gemini | groq
AI_PROVIDER=adaption
```

Adaption uses the project's backend-only `ADAPTION_API_KEY`. Gemini and Groq
use each signed-in user's own key, entered in **Settings** and encrypted at
rest with `CREDENTIAL_ENCRYPTION_KEY`. A selected provider never silently
falls back to mock; missing credentials produce a clear error.

`AI_PROVIDER=mock` remains available for local development and CI when set
explicitly.

API_AUTH_KEY: API key required for write/sensitive endpoints. When empty, authentication is disabled and all endpoints are open. Set this in `.env` to enable API key protection.

REPORTS_DIR: Path to the directory where analysis reports are stored. Defaults to `reports`. Set this in `.env` if you want a custom location.

> [!WARNING]
> Never commit `.env`. Tokens are kept out of logs and API responses by design,
> but a leaked `.env` is a real security risk.

---

## Running the backend

```bash
# start the API (from the repo root)
uvicorn app.main:app --reload --app-dir backend
```

- API docs (Swagger UI): <http://localhost:8000/docs>
- ReDoc: <http://localhost:8000/redoc>
- Health check: <http://localhost:8000/health>

### Docker

```bash
docker compose up --build
```

---

## Using the API

```bash
# health
curl http://localhost:8000/health

# fetch repo metadata (public repo, no token needed)
curl "http://localhost:8000/github/repository?owner=fastapi&name=fastapi"

# start an analysis
curl -X POST http://localhost:8000/analysis/start \
  -H "Content-Type: application/json" \
  -d '{"owner": "fastapi", "name": "fastapi", "branch": "master"}'

# poll an analysis
curl http://localhost:8000/analysis/<analysis_id>

# list / read reports
curl http://localhost:8000/reports
curl http://localhost:8000/reports/<report_id>
```

Full endpoint reference: [`docs/API.md`](docs/API.md).

---

## Testing

```bash
# run the whole test suite (uses mock providers and mocked GitHub; no keys needed)
pytest backend/tests -v

# just the unit tests, with coverage
pytest backend/tests --cov
```

The test suite is fully hermetic – it requires **no** GitHub credentials and
**no** LLM API keys. This includes the consolidated LogGuard suite
(`backend/tests/logguard`, ~150 tests + Vector envelope tests).

### Frontend tests

```bash
cd "Testing Frontend"
npm install
npm test            # Vitest + Testing Library (Log Security feature, 26 tests)
npm run build       # production build
```

---

## Project layout

```
GitShield/
├── README.md
├── LICENSE
├── .gitignore
├── .env.example
├── requirements.txt
├── requirements-dev.txt
├── pyproject.toml
├── Dockerfile
├── docker-compose.yml
├── backend/
│   ├── app/
│   │   ├── ...           # GitShield core (code analysis) app
│   │   └── logguard/    # LogGuard feature (ingestion, detection, incidents, AI)
│   └── tests/
│       ├── ...           # GitShield core tests
│       └── logguard/    # LogGuard tests
├── frontend/             # (placeholder)
├── Testing Frontend/     # working web UI (React) incl. Log Security feature
├── deployment/vector/   # Vector collector deployment (docker-compose, config, logs)
├── docs/
│   ├── ...              # architecture, API, setup, contributing
│   └── logguard/        # LogGuard blueprints, contracts, detection spec, etc.
└── reports/             # generated report output
```

---

## License

Apache 2.0 – see [LICENSE](LICENSE).

Parts of this project adapt architectural patterns (and some code) from the
Apache-2.0 licensed [devops-incident-agent](https://github.com/NotHarshhaa/devops-incident-agent)
project. Attribution is preserved; see the notes in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#attribution).
