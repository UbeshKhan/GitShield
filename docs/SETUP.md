# GitShield — Setup guide

## Prerequisites

- Python **3.11+** (3.13 works)
- `git`
- Optionally: Docker (not required)

No GPU, no local model, no extra services. The whole thing runs on the
lightweight development hardware in the team (a 4 GB laptop can run the
server in mock mode).

## 1. Clone and enter the repo

```bash
git clone <your-remote>/GitShield
cd GitShield
```

## 2. Create a virtual environment

```bash
# Windows (PowerShell)
python -m venv .venv
.venv\Scripts\activate

# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
```

## 3. Install dependencies

```bash
pip install -r requirements-dev.txt
```

## 4. Configure the environment

```bash
# Windows
Copy-Item .env.example .env
# macOS / Linux
cp .env.example .env
```

Edit `.env`:

| Variable | What it does | Required? |
| --- | --- | --- |
| `AI_PROVIDER` | `adaption` (default) \| `gemini` \| `groq` | no (default `adaption`) |
| `ADAPTION_API_KEY` | Project Adaption key (backend-only) | for the default provider |
| `CREDENTIAL_ENCRYPTION_KEY` | Encrypts user-supplied keys at rest | before users save Gemini/Groq keys |
| `GEMINI_API_KEY` | Optional backend fallback for Gemini | no |
| `GROQ_API_KEY` | Optional backend fallback for Groq | no |
| `GITHUB_TOKEN` | GitHub PAT | only for private repos |
| `DATABASE_PATH` | SQLite file location | no |

> [!TIP]
> Gemini and Groq users add their own keys in **Settings**; they are encrypted
> on the backend and never returned to the browser. `AI_PROVIDER=mock` is still
> available for local development and CI when set explicitly.

## 5. Run the API

From the repository root:

```bash
# Windows
uvicorn app.main:app --reload --app-dir backend

# macOS / Linux
uvicorn app.main:app --reload --app-dir backend
```

Then:

- Swagger UI: <http://localhost:8000/docs>
- Health: <http://localhost:8000/health>

## 6. Run the tests

```bash
pytest backend/tests -v
```

All tests run without API keys or GitHub credentials.

## 7. Docker (optional)

```bash
docker compose up --build
```

The backend starts in mock mode with no keys; mount a `.env` to enable real
providers.

## Verifying a live run (mock provider)

```bash
# start an analysis of a public repo, wait for completion
curl -X POST http://localhost:8000/analysis/start \
  -H "Content-Type: application/json" \
  -d '{"owner": "fastapi", "name": "fastapi", "wait": true}'
```

The response includes `report_id`; fetch it:

```bash
curl http://localhost:8000/reports/<report_id>
```

The rendered markdown report is written to `reports/`.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `401/403` from `/github/repository` | Set a valid `GITHUB_TOKEN` for private repos |
| Provider returns a missing-credential error | The selected provider has no key. Add a Gemini/Groq key in Settings, or set the backend Adaption key |
| Port in use | Change the port in your uvicorn/docker command |
| `data/gitshield.db` locked | Stop the running server; SQLite WAL files are locked while open |
