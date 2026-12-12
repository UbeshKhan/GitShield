# GitShield — Deep Reliability & Security Audit

**Date:** 2026-12-08
**Auditor scope:** Independent code review + verification of Backend Stabilization Sprint claims
**Environment:** Python 3.13.14, Windows 11, `c:\Projects\GitShield\.venv`

---

## 1. Executive Summary

The Backend Stabilization Sprint delivered a meaningful improvement to the reliability surface. All 6 reported mypy errors are resolved, and the new `test_reliability.py` suite (18 tests) covers GitHub retry, LLM failure modes, semaphore concurrency, and DB-lock retry.

However, this audit identifies **5 significant gaps** that were not addressed or were described inaccurately in the stabilization report:

| ID | Severity | Finding |
|----|----------|---------|
| S-01 | **CRITICAL** | No API authentication on any endpoint |
| S-02 | **HIGH** | `wait=true` path bypasses the `BoundedSemaphore` |
| S-03 | **HIGH** | No rate limiting or request-body size limit |
| C-01 | **MEDIUM** | `Database._query` has no lock-retry logic (asymmetric with `_exec`) |
| G-01 | **MEDIUM** | `github_max_retries` was claimed in the stabilization report but does not exist in `config.py` |

All other stabilization claims are verified as accurate.

---

## 2. Verification Results (Task 6 — Independent Verification)

All checks were executed from a clean process. No previous reports were relied upon.

| Check | Command | Result |
|-------|---------|--------|
| Full pytest + coverage | `.venv\Scripts\python.exe -m pytest --cov=app --cov-report=term-missing` | **92 passed, 1 warning, 82% coverage** |
| Ruff lint | `.venv\Scripts\python.exe -m ruff check backend/app backend/tests` | **All checks passed** |
| Ruff format | `.venv\Scripts\python.exe -m ruff format --check backend/app backend/tests` | **61 files already formatted** |
| Mypy | `.venv\Scripts\python.exe -m mypy backend/app` | **0 errors in 51 source files** |
| Frontend build | `npx vite build` (Testing Frontend) | **Built in 7.13s, 215.98 kB JS + 16.57 kB CSS** |

**Verdict:** All 5 verification checks pass. The stabilization report's claims of 92 tests / 82% coverage / 0 mypy errors are accurate.

---

## 3. Concurrency Audit (Task 1)

### 3.1 Semaphore enforcement — PARTIAL

**File:** `backend/app/services/analysis_service.py` lines 79–81

```python
self._concurrency_semaphore = threading.BoundedSemaphore(
    max(1, self.settings.max_concurrent_analyses)
)
```

The semaphore is acquired in `_execute_and_persist` (line 115):

```python
with self._concurrency_semaphore:
    out = self.execute(owner, name, branch)
```

**Finding S-02 (HIGH):** The `wait=true` code path in `backend/app/api/routes/analysis.py` lines 53–70 calls `service.execute()` directly, **bypassing the semaphore entirely**:

```python
if payload.wait:
    run = service.start_analysis(owner, name, branch)
    ...
    out = service.execute(owner, name, payload.branch)  # No semaphore
```

Only the `wait=false` background path (line 72 → `start_in_background` → `_execute_and_persist`) is protected by the semaphore. Multiple simultaneous `wait=true` requests can run unbounded analyses in parallel.

**Impact:** A burst of 50 concurrent `wait=true` requests will all execute in parallel, saturating SQLite write locks, exhausting LLM API rate limits, and consuming memory beyond the configured limit.

**Recommended fix:** Wrap `service.execute()` in the `wait=true` path with the same semaphore, or introduce a shared `acquire_concurrency_slot()` method on `AnalysisService` and call it from both paths.

### 3.2 Semaphore release on failure — CORRECT

The `with` statement in `_execute_and_persist` guarantees release even when `execute()` raises. The `except` block at line 123 does not re-raise into the `with` scope, so the semaphore is released before the exception propagates.

**Verdict:** No permanent blocking risk for the `wait=false` path.

### 3.3 Simultaneous requests — SAFE for wait=false

`BoundedSemaphore` is thread-safe. With `max_concurrent_analyses=1` (the default), only one background analysis runs at a time; all others queue. This is correct.

---

## 4. Database Reliability Audit (Task 2)

### 4.1 Retry implementation — CORRECT for lock errors only

**File:** `backend/app/storage/database.py` lines 82–102

```python
_DB_LOCK_RETRIES = 5
_DB_LOCK_SLEEP = 0.1  # seconds

def _exec(self, sql, params=()):
    for attempt in range(self._DB_LOCK_RETRIES):
        try:
            with self._lock:
                cur = self._conn.execute(sql, params)
                self._conn.commit()
                return cur
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc).lower() and attempt < self._DB_LOCK_RETRIES - 1:
                sleep_s = self._DB_LOCK_SLEEP * (attempt + 1)
                ...
                time.sleep(sleep_s)
                continue
            raise
```

**Retry backoff schedule:** 0.1s, 0.2s, 0.3s, 0.4s, 0.5s (linear, total ≈ 1.5s). Correct.

**Only retries on "locked"** — verified: the condition is `"locked" in str(exc).lower()`. Other `OperationalError` subtypes (e.g., "database corruption") propagate immediately.

**Exhaustion behavior:** After 5 failed attempts, the last `OperationalError` is re-raised. No silent data loss.

### 4.2 Duplicate writes — SAFE

Each `_exec` call acquires `self._lock` (a `threading.Lock`), executes, and commits atomically. A retry after a lock error means the previous attempt **did not complete**, so there is no partial commit to worry about. WAL mode (`PRAGMA journal_mode=WAL`) ensures that a failed write leaves the database in a consistent state.

### 4.3 `_query` method — NO RETRY LOGIC (Finding C-01, MEDIUM)

**File:** `backend/app/storage/database.py` lines 104–106

```python
def _query(self, sql, params=()):
    with self._lock:
        return self._conn.execute(sql, params).fetchall()
```

Read queries do **not** retry on `OperationalError`. Under WAL mode, readers are not normally blocked by writers, so this is low-risk in practice. However, if the WAL file itself becomes locked (e.g., disk I/O stall), `_query` will raise immediately with no retry, while `_exec` will retry. This is an **asymmetry** that could cause inconsistent error behavior between read and write paths.

**Impact:** Low in normal operation. A reader thread could see a transient `OperationalError` that a writer thread would have retried.

**Recommended fix:** Apply the same retry loop to `_query`, or extract a shared `_with_retry(sql, params, fetch=False)` helper.

### 4.4 `time.sleep` blocking concern

`time.sleep` in `_exec` blocks the calling thread. For a single-process FastAPI app running on `uvicorn` with thread-based request handling, this is acceptable. It would be a problem if the database layer were ever called from an async context (e.g., a Starlette async middleware). Currently it is not — all route handlers are `def` (sync), so the thread pool handles them.

**Verdict:** Safe under current architecture. Document this assumption.

---

## 5. Gemini/Groq Reliability Audit (Task 3)

### 5.1 `llm_timeout` propagation — VERIFIED CORRECT

**File:** `backend/app/config.py` line 66
**File:** `backend/app/llm/factory.py` lines 54, 61
**File:** `backend/app/llm/gemini.py` line 38
**File:** `backend/app/llm/groq.py` line 38

```
config.py:   llm_timeout: float = 60.0
factory.py:  timeout=settings.llm_timeout
gemini.py:   self._http = httpx.Client(timeout=timeout)
groq.py:     self._http = httpx.Client(timeout=timeout)
```

The timeout **is** passed to the actual `httpx.Client` constructor. The default is 60s for Gemini and 90s for Groq (set in the `__init__` defaults, not in `config.py` — `config.py` only sets the factory-level default).

### 5.2 Timeout handling — CORRECT

`httpx.Client(timeout=...)` applies the timeout to all request phases (connect, read, write, pool). On timeout, `httpx.TimeoutException` is raised, which is a subclass of `httpx.HTTPError`, caught at line 54 (gemini) / line 58 (groq) and re-raised as `LLMError`.

### 5.3 HTTP 429 and 5xx — NO RETRY, IMMEDIATE FAILURE

**File:** `backend/app/llm/gemini.py` line 57–58
**File:** `backend/app/llm/groq.py` line 61–62

```python
if resp.status_code >= 400:
    raise LLMError(f"gemini API error {resp.status_code}: {resp.text[:300]}")
```

Both providers raise `LLMError` immediately on any 4xx/5xx response. There is **no retry logic** in the LLM layer. This is a design choice: the agent layer (in `agents/base.py`) catches `LLMError` and falls back to static/heuristic analysis. So an unavailable provider degrades gracefully but does **not** retry.

**Impact:** If a provider returns a transient 429 (rate limit) or 503 (service unavailable), the analysis falls back to static analysis immediately. The user gets results, but with reduced AI quality. No retry means a brief provider outage wastes an entire AI-enabled analysis run.

**Severity:** MEDIUM — acceptable for a lightweight tool, but worth documenting as a known limitation.

**Recommended fix:** Add a configurable `llm_max_retries` (default 2) with exponential backoff in `GeminiProvider.complete()` and `GroqProvider.complete()`, retrying only on 429 and 5xx (not on 401/403 auth errors).

### 5.4 Malformed JSON — HANDLED

**File:** `backend/app/llm/gemini.py` lines 60–63
**File:** `backend/app/llm/groq.py` lines 64–71

Both providers wrap `resp.json()` in a try/except that catches `json.JSONDecodeError` and `ValueError`, raising `LLMError` with a descriptive message.

### 5.5 API key protection — VERIFIED CORRECT

**File:** `backend/app/utils/logging.py` lines 27–30

```python
def register_secret(value: str | None) -> None:
    if value and len(value) >= 8:
        _SECRET_VALUES.append(value)
```

Both `GeminiProvider.__init__` and `GroqProvider.__init__` call `register_secret(api_key)` before storing the key. The `SecretFilter` applied to all log handlers will replace any occurrence of the key with `[REDACTED]` in log output. The generic regex patterns also catch unregistered `ghp_` and `sk-` prefixes.

**Verdict:** API keys are protected from logs.

### 5.6 Can an unavailable provider crash the pipeline?

**File:** `backend/app/agents/base.py` (agents use try/except LLMError internally)

The agent layer catches `LLMError` and falls back to static analysis. The pipeline in `analysis_service.py` does **not** wrap `execute()` in a try/except for `LLMError` — it relies on the agents to handle it. An unhandled exception in a non-agent part of the pipeline (e.g., the `FileFetcher` or `ReportStore`) would propagate to the API handler, which returns a 500. This is correct behavior.

**Verdict:** Provider unavailability does not crash the pipeline; it degrades to static analysis.

### 5.7 Live provider verification

No API keys were available in this audit environment. All provider tests use `httpx.MockTransport`. **Live API verification was NOT performed** and is not claimed.

---

## 6. GitHub Reliability Audit (Task 4)

### 6.1 Retry mechanism

**File:** `backend/app/github_integration/client.py` lines 27–28

```python
RETRYABLE_STATUS = {403, 429}
MAX_RETRIES = 3
```

**Finding G-01 (MEDIUM):** The stabilization report stated that `github_max_retries` was added to `config.py` as a configurable setting. **This is incorrect.** `config.py` has no `github_max_retries` field. The retry count is a hardcoded module-level constant (`MAX_RETRIES = 3`), not configurable via settings or environment variable.

**Impact:** Operators cannot tune retry behavior without modifying source code.

**Recommended fix:** Add `github_max_retries: int = 3` to `Settings` and pass it to `GitHubClient.__init__`.

### 6.2 Timeout handling

`GitHubClient` uses `self.timeout` (from `settings.github_timeout`, default 20s) for the `httpx.Client`. On `httpx.TimeoutException`, the client retries up to `MAX_RETRIES` times with exponential backoff (`2.0**attempt` = 2s, 4s, 8s). After exhaustion, raises `GitHubAPIError`.

**Verdict:** Correct.

### 6.3 HTTP 429 rate limit handling

**File:** `backend/app/github_integration/client.py` lines 137–152

```python
if resp.status_code in RETRYABLE_STATUS:
    retry_after = float(resp.headers.get("Retry-After", "1") or 1)
    if attempt < MAX_RETRIES:
        time.sleep(min(retry_after, 10))
        continue
    if resp.status_code == 429:
        raise RateLimitExceeded(...)
```

Retries 429 using the `Retry-After` header (capped at 10s). If retries are exhausted, raises `RateLimitExceeded` specifically.

**Verdict:** Correct.

### 6.4 HTTP 5xx errors — NOT RETRIED

`RETRYABLE_STATUS = {403, 429}`. HTTP 500/502/503 are **not** in the retry set. A 5xx response falls through to `if resp.status_code >= 400: self._raise_for_status(...)`, which raises `GitHubAPIError` immediately.

**Impact:** Transient GitHub server errors (502/503) are not retried. This is conservative and prevents excessive request amplification, but may fail on a brief GitHub outage.

**Severity:** LOW — acceptable for a lightweight tool. Document as a known limitation.

### 6.5 Invalid tokens and missing repositories

- **401 (invalid token):** Not in `RETRYABLE_STATUS`. Raises `GitHubAPIError` immediately. Correct.
- **404 (missing repo):** Not in `RETRYABLE_STATUS`. Raises `GitHubAPIError` immediately. Correct.

### 6.6 Retry exhaustion

After `MAX_RETRIES` attempts for a timeout or connection error, the last exception is re-raised wrapped in `GitHubAPIError`. No silent failure.

### 6.7 Unnecessary repeated requests

The retry loop only retries on `TimeoutException`, `ConnectError`, and `RETRYABLE_STATUS` responses. Successful responses (2xx/3xx) return immediately. No redundant requests on success.

**Verdict:** Retry behavior is clean.

---

## 7. Security Findings (Task 5)

### S-01 — No API Authentication (CRITICAL)

**File:** `backend/app/main.py` (entire app)
**Evidence:** No authentication middleware, no `APIKeyHeader`, no `OAuth2PasswordBearer`, no JWT verification. All endpoints are unauthenticated.

**Impact:**
- Any network-reachable client can trigger analyses, consuming LLM API credits (Gemini/Groq) and GitHub API rate limits.
- Any client can read all generated reports via `GET /reports/{report_id}`.
- An attacker can trigger analysis on arbitrary public repositories, using the operator's GitHub token and LLM keys.

**Recommended fix:** Add `APIKeyHeader` or `HTTPBearer` middleware. At minimum, protect `/analysis/start` and `/reports/*` with a shared secret token. For a production deployment, use OAuth2 or JWT.

### S-02 — `wait=true` Bypasses Concurrency Limit (HIGH)

See Section 3.1 (Finding S-02).

### S-03 — No Rate Limiting or Request-Body Size Limit (HIGH)

**File:** `backend/app/main.py` — no rate-limiting middleware configured.
**File:** `backend/app/schemas/analysis.py` — `AnalysisStartRequest` has no field-length constraints on `owner`, `name`, or `branch`.

**Impact:**
- An unauthenticated client can trigger unlimited analysis requests, exhausting LLM and GitHub API quotas.
- No explicit request body size limit is set on the FastAPI app (Starlette's default is unlimited).

**Recommended fix:**
- Add `slowapi` or a custom rate-limiting middleware (e.g., 10 req/min per IP for `/analysis/start`).
- Add Pydantic `max_length` constraints on `owner`, `name`, and `branch` fields.
- Configure `limit_concurrency` or `backlog` on the Uvicorn server for request-body protection.

### S-04 — CORS Default is Safe (LOW — no action)

**File:** `backend/app/config.py` line 50–53

```python
cors_origins: str = Field(
    default="http://localhost:3000,http://localhost:5173",
)
```

Default allows only localhost origins. `allow_credentials=False` is set in `main.py`. This is correct for a development tool. **No finding.**

### S-05 — GitHub Token and LLM API Key Exposure (LOW — mitigated)

**Files:** `github_integration/client.py` line 58, `llm/gemini.py` line 35, `llm/groq.py` line 34

All three call `register_secret()` in their `__init__`. The `SecretFilter` in `utils/logging.py` redacts registered secrets from all log output. The token/key is never included in exception messages or API responses.

**Residual risk:** The `_mask_secrets` function only redacts exact string matches. If the secret is truncated or modified in a log message (e.g., a partial key in a URL), the regex fallbacks (`ghp_`, `sk-`) catch the common patterns but are not exhaustive.

**Severity:** LOW. Acceptable for current threat model.

### S-06 — Input Validation (MEDIUM)

**File:** `backend/app/config.py` lines 122–140 (`normalize_owner_name`)

The regex `^[A-Za-z0-9_.-]+$` is correct for GitHub identifiers. However, `branch` in `AnalysisStartRequest` is **not** validated — it is a free-form `str | None`. A malicious branch name containing `../` or shell metacharacters could potentially be exploited if it were ever used in a file path (currently it is only used as a URL parameter, which is safe, but the lack of validation is a defense-in-depth gap).

**Recommended fix:** Add a branch-name validation pattern (e.g., `^[A-Za-z0-9/._-]+$`, max 256 chars) in the schema.

### S-07 — SQL Injection (LOW — safe)

**File:** `backend/app/storage/database.py` — all queries use parameterized `?` placeholders. No string concatenation in SQL. Safe.

### S-08 — Unsafe File Handling (MEDIUM)

**File:** `backend/app/config.py` lines 78–79

```python
database_path: str = "data/gitshield.db"
reports_dir: str = "reports"
```

These paths come from environment variables with no sanitization. An attacker who can set environment variables (e.g., via a compromised CI pipeline) could redirect the database or reports to an arbitrary path. There is no path-traversal check.

**Recommended fix:** Resolve `database_path` and `reports_dir` against a known base directory and verify the result stays within it.

### S-09 — Error Message Information Leakage (MEDIUM)

**File:** `backend/app/api/routes/analysis.py` line 68

```python
raise HTTPException(status_code=500, detail=f"analysis failed: {exc}")
```

The string representation of an exception can include file paths, internal class names, or (in edge cases) fragments of credentials. This detail is returned directly to the API client.

**Recommended fix:** Log the full exception server-side; return a generic message to the client (e.g., `"Analysis failed. Check server logs for details."`).

### S-10 — `/meta` Endpoint Information Disclosure (LOW)

**File:** `backend/app/main.py` lines 68–77

The `/meta` endpoint exposes `ai_provider`, `ai_model`, and `github_token_configured`. The boolean `github_token_configured` tells an attacker that a token is configured (and thus that API calls will be authenticated), but does not expose the token itself. This is a minor information disclosure.

**Severity:** LOW. Acceptable for a development tool. Remove or gate behind auth in production.

---

## 8. Performance and Scalability Review (Task 7)

> No benchmarks were performed in this audit. The following are code-review observations only.

### 8.1 Large Repositories

**File:** `backend/app/config.py` lines 73–74

```python
github_max_files: int = 150
github_max_file_size_kb: int = 1024  # 1 MB
```

A repository with 150 files at 1 MB each would consume ~150 MB of in-memory content before analysis. The `FileFetcher` fetches all files sequentially. For repositories with many small files (e.g., a monorepo), the GitHub API call count is the bottleneck, not memory.

**Bottleneck:** Sequential GitHub API calls. Each file is a separate `GET /repos/{owner}/{name}/contents/{path}` request. 150 files × 20s timeout × up to 3 retries = worst case ~9000s (2.5 hours) before the analysis times out. In practice, GitHub API responses are much faster, but the sequential pattern is a scalability limit.

**Recommendation:** Batch file fetching where possible (GitHub contents API supports directory listing with recursive tree), or add a total-fetch-time budget.

### 8.2 Memory Usage

All file contents are held in memory as `RepoSourceFile` objects for the duration of the analysis. With `max_concurrent_analyses=1` (default), only one analysis runs at a time, so memory is bounded by a single analysis. If `max_concurrent_analyses` is increased, memory scales linearly with the number of concurrent analyses.

**No memory limit** is enforced per file or per analysis. A pathological case (150 files × 1 MB = 150 MB per analysis) is manageable on the team's 16 GB laptops, but would be problematic on a 4 GB machine.

### 8.3 GitHub API Request Volume

- 1 request for repo metadata
- 1 request for tree listing
- Up to 150 requests for individual file contents
- Total: ~152 requests per analysis

GitHub's unauthenticated rate limit is 60 requests/hour per IP. With an authenticated token, it is 5,000 requests/hour. **A single analysis with 150 files consumes ~3% of the authenticated hourly limit.** This is safe for single-user usage but would exhaust the limit quickly with multiple concurrent analyses.

### 8.4 SQLite Limitations

SQLite in WAL mode supports concurrent readers and a single writer. The `threading.Lock` in `Database` serializes all writes. Under high concurrency (if `max_concurrent_analyses` is increased significantly), the lock becomes a serialization point. SQLite's `busy_timeout` is not set — the retry logic in `_exec` handles this manually, which is correct but adds 0.1–0.5s of sleep per contention.

For the intended lightweight deployment (single user, <10 concurrent analyses), SQLite is appropriate. Beyond ~50 concurrent writers, a migration to PostgreSQL would be necessary.

### 8.5 Slow AI Provider Responses

With `llm_timeout=60s` and `max_concurrent_analyses=1`, a single slow LLM call blocks the entire analysis queue. If the Gemini API is slow (e.g., model is overloaded), analyses will queue indefinitely with no visible progress to the user (for `wait=true` requests, the 60s `_WAIT_TIMEOUT_SECONDS` applies).

**No LLM retry logic** (see Section 5.3) means a transient 429 or 503 wastes the full 60s timeout before falling back to static analysis.

---

## 9. Remaining Technical Debt

| Item | Description | Origin |
|------|-------------|--------|
| `github_max_retries` missing from config | Claimed in stabilization report; not in code | Stabilization Sprint |
| `wait=true` semaphore bypass | Concurrency limit not enforced for synchronous path | Stabilization Sprint |
| `_query` lock-retry asymmetry | Read path has no retry; write path does | Original implementation |
| No LLM retry logic | 429/5xx falls back to static analysis immediately | Original implementation |
| No API authentication | All endpoints open to any client | Original implementation |
| `Agent.run()` returns `Any` | LSP fix in stabilization sprint widened the type | Stabilization Sprint |
| `time.sleep` in DB retry | Blocking; incompatible with future async migration | Stabilization Sprint |
| No benchmark suite | No load/throughput tests exist | Original implementation |

---

## 10. Prioritized Recommendations

### P0 — Must fix before any external deployment

| # | Action | Files |
|---|--------|-------|
| 1 | Add API authentication (shared-secret or OAuth2) to all write endpoints | `main.py`, new `auth.py` |
| 2 | Fix `wait=true` semaphore bypass in `analysis.py` | `analysis.py`, `analysis_service.py` |
| 3 | Add rate limiting (per-IP, 10 req/min on `/analysis/start`) | `main.py`, new middleware |
| 4 | Sanitize `database_path` and `reports_dir` against path traversal | `config.py` |

### P1 — Should fix in the next sprint

| # | Action | Files |
|---|--------|-------|
| 5 | Add `github_max_retries` to `Settings` and wire it into `GitHubClient` | `config.py`, `client.py` |
| 6 | Add LLM retry (2 attempts, exponential backoff) for 429/5xx only | `gemini.py`, `groq.py` |
| 7 | Apply lock-retry to `Database._query` for symmetry | `database.py` |
| 8 | Add `max_length` Pydantic constraints on `branch` field | `schemas/analysis.py` |
| 9 | Return generic error message to client in `analysis.py` line 68; log full detail server-side | `analysis.py` |

### P2 — Nice to have

| # | Action | Files |
|---|--------|-------|
| 10 | Add a total GitHub fetch-time budget (e.g., 120s) to prevent unbounded sequential fetching | `file_fetcher.py` |
| 11 | Remove `/meta` endpoint in production mode (gate behind `app_env != "production"`) | `main.py` |
| 12 | Add integration tests for the `wait=true` path with concurrent requests | `tests/` |
| 13 | Document the SQLite single-writer limitation and migration path to PostgreSQL | `docs/` |

---

## Appendix A — Audit Evidence Summary

**Commands executed (all from `c:\Projects\GitShield`):**

```powershell
# 1. Full test suite with coverage
.venv\Scripts\python.exe -m pytest --cov=app --cov-report=term-missing
# → 92 passed, 1 warning, 82% coverage

# 2. Ruff lint
.venv\Scripts\python.exe -m ruff check backend/app backend/tests
# → All checks passed!

# 3. Ruff format check
.venv\Scripts\python.exe -m ruff format --check backend/app backend/tests
# → 61 files already formatted

# 4. Mypy
.venv\Scripts\python.exe -m mypy backend/app
# → Success: no issues found in 51 source files

# 5. Frontend production build
cd "Testing Frontend"; npx --yes vite build
# → 1591 modules, built in 7.13s
```

**Live provider verification: NOT PERFORMED** (no API keys available in audit environment).

**Files reviewed (primary):**
- `backend/app/services/analysis_service.py` (249 lines)
- `backend/app/storage/database.py` (262 lines)
- `backend/app/llm/gemini.py` (84 lines)
- `backend/app/llm/groq.py` (82 lines)
- `backend/app/llm/factory.py` (67 lines)
- `backend/app/llm/base.py` (54 lines)
- `backend/app/github_integration/client.py` (209 lines)
- `backend/app/api/routes/analysis.py` (85 lines)
- `backend/app/api/routes/reports.py` (69 lines)
- `backend/app/api/dependencies.py` (29 lines)
- `backend/app/main.py` (82 lines)
- `backend/app/config.py` (140 lines)
- `backend/app/utils/logging.py` (67 lines)
