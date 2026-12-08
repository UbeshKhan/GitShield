# GitShield

GitShield is an AI-powered GitHub code analysis platform. It connects to a GitHub
repository, analyzes the source code, and produces a detailed, prioritized report
covering bugs, security vulnerabilities, code quality, and dependency issues.

It combines **deterministic static scanners** with **AI agents** (backed by
pluggable LLM providers) so that findings are reproducible and clearly attributed
to either a scanner or an AI.

> [!NOTE]
> The backend is the focus of this repository. A `frontend/` placeholder is
> provided for a future web UI.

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

## Technology stack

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
# edit .env (you can run in mock mode with no keys at all)
```

---

## Configuration

All configuration is read from environment variables (optionally via a `.env`
file). See [`.env.example`](.env.example) for the full list.

The most important knob:

```bash
# mock (default, no keys needed) | gemini | groq
AI_PROVIDER=mock
```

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
**no** LLM API keys.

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
│   ├── app/            # the FastAPI application
│   └── tests/          # hermetic test suite
├── frontend/           # (placeholder) future web UI
├── docs/               # architecture, API, setup, contributing
└── reports/            # generated report output
```

---

## License

Apache 2.0 – see [LICENSE](LICENSE).

Parts of this project adapt architectural patterns (and some code) from the
Apache-2.0 licensed [devops-incident-agent](https://github.com/NotHarshhaa/devops-incident-agent)
project. Attribution is preserved; see the notes in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#attribution).
