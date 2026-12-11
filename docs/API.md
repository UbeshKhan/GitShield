# GitShield — API reference

Base URL: `http://localhost:8000` (or your deployed host). Interactive docs
are served at `/docs` (Swagger UI) and `/redoc`.

> [!NOTE]
> All requests are **read-only**. GitShield never modifies the analyzed
> repository or pushes anything to GitHub.

## System

### `GET /health`

Liveness and dependency check. Never includes secrets.

```json
{
  "status": "ok",
  "app": "gitshield",
  "version": "0.1.0",
  "env": "development",
  "ai_provider": "mock",
  "github_configured": false,
  "database_ok": true
}
```

`status` is `"ok"` or `"degraded"` (when the database is unreachable).

### `GET /meta`

Non-sensitive runtime metadata (effective provider, model, whether a GitHub
token is configured, supported source extensions).

## GitHub

### `GET /github/repository`

Fetch repository metadata and branches.

| Query param | Type | Required | Notes |
| --- | --- | --- | --- |
| `owner` | string | yes | GitHub owner/org, validated |
| `name` | string | yes | repository name, validated |
| `branch` | string | no | default: repository's default branch |

Public repositories work without a token; private ones require
`GITHUB_TOKEN`.

```json
{
  "repository": {
    "owner": "fastapi",
    "name": "fastapi",
    "full_name": "fastapi/fastapi",
    "default_branch": "master",
    "language": "Python",
    "stars": 78000,
    "private": false
  },
  "branches": [ { "name": "master", "protected": true } ],
  "authenticated": false
}
```

Errors: `400` (invalid owner/name), `404` (repo not found / not visible),
`502` (other GitHub errors).

## Analysis

### `POST /analysis/start`

Start an analysis.

```json
{ "owner": "fastapi", "name": "fastapi", "branch": "master", "wait": true }
```

- `wait` (default `false`): with `false` the run executes in the background
  and the response returns immediately with the run `id`. With `true` the
  request blocks until completion (bounded) and returns the final status.

Response `202`:

```json
{
  "id": "f1a2…",
  "owner": "fastapi",
  "name": "fastapi",
  "branch": "master",
  "status": "pending",
  "report_id": null
}
```

### `GET /analysis/{analysis_id}`

Poll a run's status. `status` is one of
`pending | running | completed | failed | cancelled`. When completed,
`report_id` links to the report. `404` if unknown.

## Reports

### `GET /reports`

List generated reports (most recent first). Optional `?repository=owner/name`.

### `GET /reports/{report_id}`

Fetch a full report: summary, prioritized findings (each with severity,
category, location, evidence, detection source), recommendations, and the
path to the rendered markdown. `404` if unknown.

A finding looks like:

```json
{
  "id": "9c2f…",
  "title": "Hardcoded credential or secret in source",
  "severity": "high",
  "category": "security",
  "file_path": "app/config.py",
  "line_number": 12,
  "evidence": "API_KEY = \"sk-abc123…\"",
  "suggested_fix": "Move the value to an environment variable…",
  "confidence": 0.9,
  "detection_source": "scanner"
}
```

> [!IMPORTANT]
> `detection_source` of `ai` marks findings produced by a language model and
> not independently verified. `scanner` / `heuristic` findings come from
> deterministic, reproducible rules.
