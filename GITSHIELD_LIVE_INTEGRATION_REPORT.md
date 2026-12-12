# GitShield — Live Integration & Deployment Readiness Report

**Date:** 2026-12-10
**Environment:** Windows 11, Python 3.13.14, `.venv` (fastapi 0.115.6, pydantic 2.10.4, pydantic-settings 2.7.0, httpx 0.28.1)
**Credentials available:** NONE (no GitHub PAT, no Gemini/Groq/Adaption API key, no `AI_PROVIDER` env var)

> No real credential was ever printed. The GitHub test used the unauthenticated
> public path (no token needed). The AI provider connectivity check used a
> clearly-marked **dummy key** (never a real one) and masked it in output.
> No external repository was modified. Nothing was committed or pushed.

---

## Classification Legend

| Status | Meaning |
|---|---|
| **VERIFIED** | Exercised end-to-end with real external evidence in this run |
| **PARTIALLY VERIFIED** | Some sub-claims verified; others blocked or not exercised |
| **NOT TESTED** | Blocked (no credential / no network / out of scope) — not a failure |
| **FAILED** | A claim that should hold did not |

---

## 1. GitHub Live Integration

**Classification: PARTIALLY VERIFIED** (public/unauthenticated path VERIFIED; authenticated PAT path NOT TESTED — no token available)

Live network calls to `https://api.github.com` using the real `GitHubClient`
(`backend/app/github_integration/client.py`), unauthenticated, against
`octocat/Hello-World`:

| Check | Result | Evidence |
|---|---|---|
| Repository metadata (`GET /repos/...`) | VERIFIED | `full_name=octocat/Hello-World, default_branch=master, private=False, size_kb=1` in **421.8 ms** |
| Branch selection (`GET .../branches`) | VERIFIED | 3 branches returned; requested default branch present in list, **340.0 ms** |
| Git tree (`GET .../git/trees/{ref}?recursive`) | VERIFIED | `blob_count=1, truncated=False, sample=[README]`, **333.7 ms** |
| File contents (`GET .../contents/...`) | VERIFIED | `README` fetched, `size=13, encoding=base64`, **308.2 ms** |
| Error handling (404) | VERIFIED | non-existent repo → clean `GitHubAPIError status=404`, **296.1 ms** |
| Rate-limit introspection | VERIFIED | unauthenticated quota `limit=60`; remaining went 18 → 13 (5 calls consumed) |
| Retry / backoff behaviour | PARTIALLY VERIFIED | Code path present (`RETRYABLE_STATUS={403,429}`, exponential backoff, honours `Retry-After`); live 429-retry NOT exercised (unauthenticated quota did not trip) |
| Token sanitisation (no secret in logs) | VERIFIED | `register_secret(token)` masks the PAT; the 404 error message contains no token |
| **Authenticated PAT fetch** | **NOT TESTED** | No `GITSHIELD_GITHUB_TOKEN` supplied |

**Rate-limit handling:** the unauthenticated limit is 60 req/hour. The
public path works but is heavily rate-limited — a PAT (`public_repo` scope)
is required for meaningful real-repo analysis. With a PAT the limit rises to
5,000 req/hour.

---

## 2. Live AI Provider Integration

**Classification:**
- **Gemini — PARTIALLY VERIFIED** (endpoint reachable + error handling VERIFIED; live analysis NOT TESTED)
- **Groq — PARTIALLY VERIFIED** (endpoint reachable + error handling VERIFIED; live analysis NOT TESTED)
- **Adaption — PARTIALLY VERIFIED** (endpoint reachable + error handling VERIFIED; live analysis NOT TESTED)

No valid API keys were available, so **no real code-analysis request
completed against a live provider.** What WAS verified with a dummy key
(masked in output):

| Provider | Endpoint | Live connectivity | Auth-rejection surfaced as | Live analysis |
|---|---|---|---|---|
| Gemini | `generativelanguage.googleapis.com` `:generateContent` | VERIFIED | `LLMError: gemini API error 400 "API key not valid"` | NOT TESTED |
| Groq | `api.groq.com/openai/v1/chat/completions` | VERIFIED | `LLMError: groq API error 401 "Invalid API Key"` | NOT TESTED |
| Adaption | `api.prod.adaptionlabs.ai/api/v1/responses` | VERIFIED | `LLMError: adaption API error 403 "Invalid token. Please sign in"` | NOT TESTED |

For each provider, verified (via the real provider classes):
- **Actual API connectivity** — each endpoint is network-reachable and returns
  a well-formed provider error (proves egress + request construction).
- **Model availability** — could NOT be verified without a valid key.
- **Request/response parsing** — request construction confirmed; response
  parsing (text/JSON extraction) is NOT exercised by a real successful
  completion. The parsing path IS covered by the mocked-HTTP unit tests
  (38 checks, prior sprint).
- **Timeout & error handling** — VERIFIED: every provider raises
  `LLMError` on a failed call rather than crashing or silently falling back.

**The mock provider** remains the fully-verified, deterministic local path
and is what the full pipeline test (below) uses.

---

## 3. Full Pipeline Test (one real GitHub repository)

**Classification: VERIFIED** (live unauthenticated GitHub fetch + full
pipeline; AI stage uses mock because no live key is available)

Ran `pallets/flask`@`main` through the entire pipeline via
`AnalysisService.execute()` with a live `GitHubClient` (bounded to
`github_max_files=6`) and the mock provider, against a fresh SQLite DB:

```
GitHub fetch -> Code Intelligence -> Analysis agents
   -> Finding Verification -> Deduplication -> Risk scoring
   -> Report generation -> Database persistence
```

| Item | Value |
|---|---|
| Repository | `pallets/flask` @ `main` |
| Total pipeline wall time | **4,425 ms** |
| Agents executed | bug_detection, security_analysis, code_quality, dependency_analysis |
| Findings | 3 (all `dependency`, `Severity.LOW`) |
| Verification | all 3 `likely` (heuristic+mock) |
| Risk / top severity | top_severity = LOW |
| Markdown report | written to `reports/` (on disk) |
| DB report id | `aa1e2e9e27004f7f` (persisted) |
| Fallbacks (all expected for mock) | 5 agents reported "deterministic scanner" fallback |

> The 3 dependency findings are low-severity (stale dev-dep versions in
> Flask's own manifest) — a real, correct result for a healthy production
> repo. The pipeline produced no false criticals.

---

## 4. Persistence & Restart

**Classification: VERIFIED**

Generated an analysis, saved its report (DB + markdown), then **reopened the
database in a fresh process** (no shared in-memory state — the local
stand-in for a backend restart) and re-read the report:

| Check | Result |
|---|---|
| Report retrievable after restart | VERIFIED (`retrieved_after_restart=true`) |
| `repository` / `branch` intact | VERIFIED (`pallets/flask` / `main`) |
| Finding count intact | VERIFIED (3 in, 3 out) |
| Verification statuses persisted | VERIFIED (`[likely, likely, likely]`) |
| Severities persisted | VERIFIED (3 × LOW) |
| `ai_provider` field persisted | VERIFIED (`mock`) |
| Markdown file on disk | VERIFIED (`gitshield_pallets_flask_main_*.md`) |
| Report list count | VERIFIED (1) |

All expected data survived the restart intact.

---

## 5. Deployment Readiness Inspection

**Classification: PARTIALLY VERIFIED** — two defects found and fixed; the
rest is production-shaped but needs operational configuration.

| Area | Finding | Classification |
|---|---|---|
| **Config env-var naming (defect #1)** | `.env.example` / `Dockerfile` / `docker-compose.yml` document **unprefixed** names (`GITHUB_TOKEN`, `GEMINI_API_KEY`, `AI_PROVIDER`, …) but `Settings` reads only **`GITSHIELD_`-prefixed** names, so a user following the docs could never load a GitHub token or enable a live provider. | **FIXED (HIGH)** |
| **Secret leak in auth (defect #2)** | `require_auth` (`backend/app/api/dependencies.py`) had a debug `print(f"…api_key={api_key}, expected={settings.api_auth_key}")` that wrote both the user-supplied `X-API-Key` and the server's `api_auth_key` to stdout, bypassing the log redaction filter. | **FIXED (HIGH)** |
| Production CORS | `cors_origins` defaults to two localhost origins. Fine for dev; a remote frontend requires setting `GITSHIELD_CORS_ORIGINS`. `allow_credentials=False`, `allow_headers=[*]`. | VERIFIED (needs config) |
| Authentication | API-key via `X-API-Key` header; **disabled when `api_auth_key` is empty** (dev default). Uses constant-time `hmac.compare_digest`. | VERIFIED |
| Environment variables | Typed `Settings` (pydantic-settings), all integrations optional, degrades to mock with no keys. | VERIFIED |
| Secret handling | `register_secret` + `SecretFilter` redact GitHub PATs (`ghp_*`/`gho_*`/…) and LLM keys (`sk-*`) from logs. | VERIFIED |
| Database configuration | SQLite at `DATABASE_PATH` (default `data/gitshield.db`); Docker mounts a `gitshield-data` volume. Path-traversal validator present. | VERIFIED |
| Docker configuration | `Dockerfile` (python:3.11-slim) + `docker-compose.yml`; runs mock by default; SQLite on a named volume. | VERIFIED (not built/run this sprint) |
| Health endpoint | `GET /health` reports status, version, provider, DB ok; **no secrets**. | VERIFIED |
| Logging & exception handling | Structured logging with `SecretFilter`; analysis route returns generic 500s and logs details server-side only. | VERIFIED |

### Defect #1 — config env-var naming (HIGH) — FIXED

**Root cause:** `Settings` uses `env_prefix="GITSHIELD_"`, but the
deployment docs (`.env.example`, `Dockerfile`, `docker-compose.yml`) use
unprefixed names. Empirically confirmed: with only `GITHUB_TOKEN` set,
`Settings.github_token` was `None` (ignored).

**Fix (backward compatible):** `backend/app/config.py` now maps each
documented bare name to its `GITSHIELD_`-prefixed equivalent when the bare
name is set and the prefixed name is not (`_apply_bare_env_fallbacks`, run in
`get_settings()`). The prefixed form always wins. This restores the
documented path without breaking any existing deployment that uses
`GITSHIELD_*`.

**Verification:** with only bare `GITHUB_TOKEN`/`GEMINI_API_KEY`/
`AI_PROVIDER` set, `effective_provider()` now correctly resolves to `gemini`
and the token is loaded. All 184 tests still pass.

### Defect #2 — secret leak in `require_auth` (HIGH) — FIXED

**Root cause:** a debug `print` of both the supplied key and the expected
key, which bypasses the `SecretFilter` (it only applies to the `logging`
module, not stdout).

**Fix:** replaced with `logger.debug("require_auth: key_present=%s
auth_enabled=%s", bool(api_key), bool(settings.api_auth_key))` — no raw
secret is ever logged. No test depended on the print.

---

## 6. Final Regression

**Classification: VERIFIED**

| Check | Command | Result | Exit |
|---|---|---|---|
| Full suite + coverage | `pytest backend/tests/ --cov=backend/app` | **184 passed, 1 warning; 87% coverage** (2,946 stmts) | 0 |
| Ruff lint | `ruff check backend/` | **All checks passed** | 0 |
| Ruff format | `ruff format --check backend/` | **All files formatted** | 0 |
| Mypy | `mypy backend/app/` | **0 issues in 61 files** | 0 |
| Frontend build | `npm run build` (Testing Frontend) | **vite build OK** (1,591 modules, ~6.1s) | 0 |

The two fixed defects (config, dependencies) re-pass Ruff lint, Ruff format
and Mypy. No test was weakened, deleted or skipped.

---

## Bugs Discovered & Fixed

| # | Severity | Area | Description | Status |
|---|---|---|---|---|
| 1 | HIGH | Config | Documented unprefixed env names silently ignored by `GITSHIELD_`-prefixed `Settings` → GitHub token / live provider could never be enabled per the docs | **FIXED** (bare→prefixed fallback, backward compatible) |
| 2 | HIGH | Auth | `require_auth` printed both the supplied `X-API-Key` and the expected `api_auth_key` to stdout, bypassing log redaction | **FIXED** (redacted debug log) |

No other confirmed critical/high defects were found this sprint.

---

## Remaining Limitations

1. **No live AI analysis** — all three real providers are NOT TESTED for
   successful completions (no API keys). Connectivity, request shape,
   response-parsing (mocked), and error handling are verified; a real
   analysis run requires valid keys.
2. **Authenticated GitHub not tested** — public path only; a PAT is needed
   for high-rate real-repo analysis.
3. **Model availability / token-usage / credit-cost** not observable without
   live keys.
4. **CORS** defaults to localhost; must be configured for a hosted frontend.
5. **Frontend findings UI** does not yet surface the new verification fields
   (`verification_status`, `verification_confidence`, `verification_reasoning`)
   — a feature gap, not a defect (extra fields are ignored, build passes).
   *Not added this sprint (out of scope for a fix-only sprint).*
6. **Docker image not built/executed** this sprint (configuration inspected
   only).

---

## Production Readiness Assessment

GitShield is **production-shaped and deployable** with the fixes applied,
but is **NOT declared production-ready for live AI / authenticated GitHub
because those paths are not yet exercised with real credentials.**

**What is proven by this sprint (real external evidence):**
- Live GitHub public fetch, error handling, and rate-limit introspection work.
- All three AI provider endpoints are reachable and fail-safe.
- The full pipeline runs against a real GitHub repository and persists
  durably across a restart.
- Backend quality gates are green (184 tests, 87% cov, Ruff, Mypy,
  frontend build).
- Two high-severity defects (config naming, secret leak) fixed and
  re-verified.

**What still must be true before a production go-live:**
- Supply a GitHub PAT (`GITSHIELD_GITHUB_TOKEN` or bare `GITHUB_TOKEN`) and
  re-verify authenticated fetch + retry under rate limits.
- Supply at least one live AI provider key (`GITSHIELD_GEMINI_API_KEY` /
  `GROQ_API_KEY` / `ADAPTION_API_KEY`) and complete at least one real
  analysis end-to-end, confirming request/response parsing, model
  availability and credit consumption.
- Set production CORS origins and an `api_auth_key`.
- Build & run the Docker image in a clean environment.

Until the credential-dependent items above are demonstrated, treat live AI
and authenticated GitHub as **NOT TESTED**, not production-verified.

---

## Command Outputs (Key Evidence)

### GitHub live (unauthenticated)
```
metadata: ok=True full_name=octocat/Hello-World default_branch=master ms=421.8
branch:   ok=True branches=[master, octocat-patch-1, test] ms=340.0
tree:     ok=True blob_count=1 truncated=False ms=333.7
file:     ok=True [README size=13 base64] ms=308.2
404:     ok=True status=404 ms=296.1
rate:     limit=60 remaining_before=18 remaining_after=13
authenticated: False
```

### AI provider connectivity (dummy key, masked)
```
gemini:   LLMError "gemini API error 400 ... API key not valid"  -> endpoint reachable
groq:     LLMError "groq API error 401 Invalid API Key"          -> endpoint reachable
adaption: LLMError "adaption API error 403 Invalid token"        -> endpoint reachable
```

### Full pipeline (real repo)
```
repository=pallets/flask branch=main report_id=aa1e2e9e27004f7f
total_pipeline_ms=4425.2 agents=[bug_detection, security_analysis,
code_quality, dependency_analysis] findings=3 (3x dependency/LOW)
verification=[likely x3] top_severity=LOW
```

### Persistence after restart
```
retrieved_after_restart=True total_findings=3 repository=pallets/flask
verification_statuses=[likely, likely, likely] all_report_count=1
```

### Final regression
```
pytest: 184 passed, 1 warning in 22.46s   coverage TOTAL 2946/396 = 87%
ruff check: All checks passed
ruff format --check: All files already formatted
mypy: Success: no issues found in 61 source files
frontend: vite build -> 1591 modules transformed, built in 6.11s
```
