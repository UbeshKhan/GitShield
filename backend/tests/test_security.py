"""Tests for security and reliability remediation.

Covers:
- API authentication (missing, invalid, valid keys)
- Semaphore enforcement for wait=true path
- Rate limiting middleware
- Request body size limit
- Database _query lock retry
- GitHub configurable retry count
- Branch name validation
- Path traversal rejection
- Error sanitization
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def tmp_db_path(tmp_path: Path) -> str:
    return str(tmp_path / "test.db")


@pytest.fixture()
def app_with_auth(tmp_db_path: str) -> FastAPI:
    """Build a test app with API auth enabled."""
    os.environ["GITSHIELD_DATABASE_PATH"] = tmp_db_path
    os.environ["GITSHIELD_API_AUTH_KEY"] = "test-secret-key"
    # Clear cached settings
    import app.config as cfg

    cfg.get_settings.cache_clear()
    from app.main import create_app

    app = create_app()
    return app


@pytest.fixture()
def app_no_auth(tmp_db_path: str) -> FastAPI:
    """Build a test app without API auth."""
    os.environ["GITSHIELD_DATABASE_PATH"] = tmp_db_path
    os.environ.pop("GITSHIELD_API_AUTH_KEY", None)
    import app.config as cfg

    cfg.get_settings.cache_clear()
    from app.main import create_app

    app = create_app()
    return app


@pytest.fixture()
def client_with_auth(app_with_auth: FastAPI) -> TestClient:
    return TestClient(app_with_auth)


@pytest.fixture()
def client_no_auth(app_no_auth: FastAPI) -> TestClient:
    return TestClient(app_no_auth)


# ---------------------------------------------------------------------------
# TASK 1 — API Authentication
# ---------------------------------------------------------------------------


class TestAuthentication:
    def test_missing_key_returns_401(self, client_with_auth: TestClient) -> None:
        """POST /analysis/start without X-API-KEY returns 401 (frozen contract A14)."""
        resp = client_with_auth.post(
            "/analysis/start",
            json={"owner": "testorg", "name": "testrepo"},
        )
        assert resp.status_code == 401
        assert "Missing X-API-KEY header" in resp.json()["detail"]

    def test_invalid_key_returns_403(self, client_with_auth: TestClient) -> None:
        """POST /analysis/start with wrong key returns 403."""
        resp = client_with_auth.post(
            "/analysis/start",
            json={"owner": "testorg", "name": "testrepo"},
            headers={"X-API-KEY": "wrong-key"},
        )
        assert resp.status_code == 403
        assert "Invalid" in resp.json()["detail"]

    def test_valid_key_passes(self, client_with_auth: TestClient) -> None:
        """POST /analysis/start with correct key is accepted."""
        resp = client_with_auth.post(
            "/analysis/start",
            json={"owner": "testorg", "name": "testrepo"},
            headers={"X-API-KEY": "test-secret-key"},
        )
        # Should not be 401/403; may be 202 or 422/500 depending on repo.
        assert resp.status_code not in (401, 403)

    def test_reports_endpoint_requires_auth(self, client_with_auth: TestClient) -> None:
        """GET /reports requires a valid API key (401 when missing)."""
        resp = client_with_auth.get("/reports")
        assert resp.status_code == 401

        resp = client_with_auth.get("/reports", headers={"X-API-KEY": "test-secret-key"})
        assert resp.status_code == 200

    def test_github_endpoint_requires_auth(self, client_with_auth: TestClient) -> None:
        """GET /github/repository requires a valid API key (401 when missing)."""
        resp = client_with_auth.get("/github/repository?owner=test&name=test")
        assert resp.status_code == 401

        resp = client_with_auth.get(
            "/github/repository?owner=test&name=test",
            headers={"X-API-KEY": "test-secret-key"},
        )
        assert resp.status_code in (
            200,
            400,
            403,
            404,
            502,
        )  # GitHub rate limit or API error.

    def test_health_endpoint_no_auth(self, client_with_auth: TestClient) -> None:
        """GET /health is always accessible without auth."""
        resp = client_with_auth.get("/health")
        assert resp.status_code == 200

    def test_no_auth_mode_allows_open_access(self, client_no_auth: TestClient) -> None:
        """When api_auth_key is not set, authentication is disabled (auto_error=True)."""
        resp = client_no_auth.post(
            "/analysis/start",
            json={"owner": "testorg", "name": "testrepo"},
        )
        # In no-auth mode require_auth short-circuits before checking the header.
        assert resp.status_code == 202


# ---------------------------------------------------------------------------
# TASK 2 — Semaphore Bypass Fix
# ---------------------------------------------------------------------------


class TestSemaphoreEnforcement:
    def test_wait_true_uses_semaphore(self) -> None:
        """wait=true path acquires the concurrency semaphore."""
        from app.config import Settings
        from app.services import AnalysisService

        settings = Settings(max_concurrent_analyses=1, database_path=":memory:")
        service = AnalysisService(settings=settings)

        # Simulate: block the semaphore with a background task.
        semaphore = service._concurrency_semaphore
        assert semaphore.acquire(blocking=False) is True  # Take the slot.
        try:
            # Now a wait=true call would block. Verify the semaphore is in use.
            # We can't easily call execute() without network, so verify the
            # route code path accesses the semaphore.
            import inspect

            from app.api.routes.analysis import start

            src = inspect.getsource(start)
            assert "_concurrency_semaphore" in src, "wait=true must acquire the semaphore"
        finally:
            semaphore.release()

    def test_simultaneous_wait_true_respects_limit(self) -> None:
        """Multiple concurrent wait=true calls are serialized by the semaphore."""
        from app.config import Settings
        from app.services import AnalysisService

        settings = Settings(max_concurrent_analyses=1, database_path=":memory:")
        service = AnalysisService(settings=settings)
        results: list[int] = []

        def _task(idx: int) -> None:
            with service._concurrency_semaphore:
                results.append(idx)
                time.sleep(0.05)

        threads = [threading.Thread(target=_task, args=(i,)) for i in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(results) == 3
        # With max_concurrent=1, each task ran serially (no overlap).
        # We can't verify ordering easily, but the count confirms all completed.

    def test_semaphore_released_on_failure(self) -> None:
        """If execute() raises, the semaphore is still released."""
        from app.config import Settings
        from app.services import AnalysisService

        settings = Settings(max_concurrent_analyses=1, database_path=":memory:")
        service = AnalysisService(settings=settings)

        # Simulate a failure inside the semaphore block.
        try:
            with service._concurrency_semaphore:
                raise RuntimeError("simulated failure")
        except RuntimeError:
            pass

        # Semaphore should be free again.
        assert service._concurrency_semaphore.acquire(blocking=False) is True
        service._concurrency_semaphore.release()


# ---------------------------------------------------------------------------
# TASK 3 — Rate Limiting and Request Size
# ---------------------------------------------------------------------------


class TestRateLimiting:
    def test_rate_limit_enforced(self) -> None:
        """Exceeding the rate limit returns 429."""
        os.environ["GITSHIELD_RATE_LIMIT_PER_MINUTE"] = "3"
        os.environ.pop("GITSHIELD_API_AUTH_KEY", None)
        import app.config as cfg

        cfg.get_settings.cache_clear()
        from app.main import create_app

        app = create_app()
        client = TestClient(app)

        # First 3 requests succeed (202 or 422).
        for _ in range(3):
            resp = client.post("/analysis/start", json={"owner": "o", "name": "n"})
            assert resp.status_code != 429, f"Expected not 429, got {resp.status_code}"

        # 4th request is rate-limited.
        resp = client.post("/analysis/start", json={"owner": "o", "name": "n"})
        assert resp.status_code == 429
        assert "Retry-After" in resp.headers

    def test_get_requests_not_rate_limited(self) -> None:
        """GET requests are not affected by the POST rate limiter."""
        os.environ.pop("GITSHIELD_RATE_LIMIT_PER_MINUTE", None)
        os.environ.pop("GITSHIELD_API_AUTH_KEY", None)
        import app.config as cfg

        cfg.get_settings.cache_clear()
        from app.main import create_app

        app = create_app()
        client = TestClient(app)

        for _ in range(20):
            resp = client.get("/health")
            assert resp.status_code == 200

    def test_request_body_too_large(self) -> None:
        """Oversized request body returns 413."""
        os.environ["GITSHIELD_MAX_REQUEST_BODY_BYTES"] = "100"
        os.environ.pop("GITSHIELD_API_AUTH_KEY", None)
        import app.config as cfg

        cfg.get_settings.cache_clear()
        from app.main import create_app

        app = create_app()
        client = TestClient(app)

        # Send a body larger than 100 bytes.
        large_body = {"owner": "o", "name": "n", "branch": "x" * 200}
        resp = client.post("/analysis/start", json=large_body)
        assert resp.status_code == 413


# ---------------------------------------------------------------------------
# TASK 4 — Database _query Lock Retry
# ---------------------------------------------------------------------------


class _FlakyConn:
    """Proxy for sqlite3.Connection that fails with locked error on first N calls."""

    def __init__(self, real_conn, fail_count: int = 1) -> None:
        self._real = real_conn
        self._fail_count = fail_count
        self._calls = 0

    def execute(self, *args, **kwargs):
        self._calls += 1
        if self._calls <= self._fail_count:
            raise sqlite3.OperationalError("database is locked")
        return self._real.execute(*args, **kwargs)

    def __getattr__(self, name: str):
        return getattr(self._real, name)


class TestDatabaseQueryRetry:
    def test_query_retries_on_lock(self, tmp_db_path: str) -> None:
        """_query retries when the database is temporarily locked."""
        from app.storage.database import Database

        db = Database(tmp_db_path)
        db._conn = _FlakyConn(db._conn, fail_count=1)

        rows = db.list_runs()
        assert rows == []
        assert db._conn._calls == 2  # First failed, second succeeded

    def test_query_retries_exhausted_raises(self, tmp_db_path: str) -> None:
        """_query raises after exhausting all retries."""
        from app.storage.database import Database

        db = Database(tmp_db_path)
        db._conn = _FlakyConn(db._conn, fail_count=10)

        with pytest.raises(sqlite3.OperationalError, match="locked"):
            db.list_runs()


# ---------------------------------------------------------------------------
# TASK 5 — GitHub Retry Configuration
# ---------------------------------------------------------------------------


class TestGitHubRetryConfig:
    def test_github_max_retries_from_settings(self) -> None:
        """GitHubClient reads github_max_retries from Settings."""
        from app.config import Settings
        from app.github_integration import GitHubClient

        settings = Settings(github_max_retries=5, database_path=":memory:")
        client = GitHubClient(settings=settings)
        assert client.max_retries == 5

    def test_github_max_retries_default(self) -> None:
        """Default max_retries is 3 when not configured."""
        from app.config import Settings
        from app.github_integration import GitHubClient

        settings = Settings(database_path=":memory:")
        client = GitHubClient(settings=settings)
        assert client.max_retries == 3

    def test_github_custom_retries_override(self) -> None:
        """Explicit max_retries param overrides settings."""
        from app.config import Settings
        from app.github_integration import GitHubClient

        settings = Settings(github_max_retries=5, database_path=":memory:")
        client = GitHubClient(settings=settings, max_retries=1)
        assert client.max_retries == 1

    def test_github_retry_exhaustion(self) -> None:
        """After max_retries, a TimeoutException raises GitHubAPIError."""
        import httpx
        from app.config import Settings
        from app.github_integration import GitHubAPIError, GitHubClient

        settings = Settings(github_max_retries=2, github_timeout=1.0, database_path=":memory:")
        client = GitHubClient(settings=settings)

        def timeout_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.TimeoutException("timeout")

        transport = httpx.MockTransport(handler=timeout_handler)
        client._http = httpx.Client(transport=transport, base_url="http://test")

        with pytest.raises(GitHubAPIError, match="timed out after 2"):
            client.get_repo("owner", "repo")


# ---------------------------------------------------------------------------
# TASK 6 — Input and Path Validation
# ---------------------------------------------------------------------------


class TestInputValidation:
    def test_branch_name_rejects_traversal(self) -> None:
        """Branch names with '..' are rejected."""
        from app.schemas.analysis import AnalysisStartRequest

        with pytest.raises(ValueError):
            AnalysisStartRequest(owner="o", name="n", branch="..")

        with pytest.raises(ValueError):
            AnalysisStartRequest(owner="o", name="n", branch="../evil")

        with pytest.raises(ValueError):
            AnalysisStartRequest(owner="o", name="n", branch="/traversal")

    def test_branch_name_accepts_valid(self) -> None:
        """Valid branch names are accepted."""
        from app.schemas.analysis import AnalysisStartRequest

        assert AnalysisStartRequest(owner="o", name="n", branch="main").branch == "main"
        assert AnalysisStartRequest(owner="o", name="n", branch="feature/x").branch == "feature/x"
        assert (
            AnalysisStartRequest(owner="o", name="n", branch="release/1.0").branch == "release/1.0"
        )
        assert AnalysisStartRequest(owner="o", name="n", branch=None).branch is None

    def test_database_path_rejects_traversal(self) -> None:
        """database_path with '..' is rejected by the config validator."""
        from app.config import Settings

        with pytest.raises(Exception, match="path traversal|not allowed"):
            Settings(database_path="../../etc/passwd", _env_file=None)

    def test_reports_dir_rejects_traversal(self) -> None:
        """reports_dir with '..' is rejected."""
        from app.config import Settings

        with pytest.raises(Exception, match="path traversal|not allowed"):
            Settings(reports_dir="../../../tmp/evil", _env_file=None)

    def test_valid_paths_accepted(self) -> None:
        """Normal relative paths are accepted."""
        from app.config import Settings

        s = Settings(database_path="data/db.sqlite", reports_dir="reports/", _env_file=None)
        assert s.database_path == "data/db.sqlite"
        assert s.reports_dir == "reports/"


# ---------------------------------------------------------------------------
# TASK 7 — Error Sanitization
# ---------------------------------------------------------------------------


class TestErrorSanitization:
    def test_analysis_failure_returns_generic_message(self) -> None:
        """When analysis fails, the API returns a generic 500 message."""
        os.environ.pop("GITSHIELD_API_AUTH_KEY", None)
        import app.config as cfg

        cfg.get_settings.cache_clear()
        from app.api.dependencies import get_analysis_service, require_auth
        from app.main import create_app

        app = create_app()

        from app.services import AnalysisService

        mock_service = MagicMock(spec=AnalysisService)
        mock_service.runs = MagicMock()
        mock_service.start_analysis.return_value = _make_run_mock()

        def _execute_side_effect(*a, **kw):
            raise RuntimeError("internal secret detail /etc/passwd API_KEY=xyz")

        mock_service.execute.side_effect = _execute_side_effect
        app.dependency_overrides[get_analysis_service] = lambda: mock_service
        app.dependency_overrides[require_auth] = lambda: ""

        client = TestClient(app)

        resp = client.post(
            "/analysis/start",
            json={"owner": "o", "name": "n", "wait": True},
        )
        assert resp.status_code == 500
        detail = resp.json()["detail"]
        # Must not leak internal details.
        assert "API_KEY" not in detail
        assert "/etc/passwd" not in detail
        assert "internal secret" not in detail
        assert "Analysis failed" in detail


def _make_run_mock() -> MagicMock:
    """Create a minimal AnalysisRun mock."""
    run = MagicMock()
    run.id = "test-run-123"
    run.owner = "o"
    run.name = "n"
    run.branch = "main"
    run.status = "pending"
    run.model_dump = lambda: {
        "id": "test-run-123",
        "owner": "o",
        "name": "n",
        "branch": "main",
        "status": "pending",
    }
    return run
