# GitShield Frontend

This directory is reserved for the GitShield web UI (dashboard, repository
selection, and report visualization). It is **not** implemented yet.

The UI will call the backend REST API described in [`../docs/API.md`](../docs/API.md):

- `GET /health`
- `GET /github/repository`
- `POST /analysis/start`
- `GET /analysis/{analysis_id}`
- `GET /reports`
- `GET /reports/{report_id}`

Planned stack: a lightweight SPA (e.g. React or Svelte) served locally, talking
to the FastAPI backend. No heavy build tooling is required for the backend.
