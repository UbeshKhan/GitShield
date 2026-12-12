"""Reliability tests: GitHub retry, provider timeouts, concurrency, DB locks.

All external calls are mocked — no network, no API keys.
"""

from __future__ import annotations

import sqlite3
from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import pytest
from app.config import Settings
from app.github_integration.client import GitHubAPIError, GitHubClient
from app.llm.adaption import AdaptionProvider
from app.llm.base import LLMError
from app.llm.factory import build_provider
from app.llm.gemini import GeminiProvider
from app.llm.groq import GroqProvider


def _settings() -> Settings:
    return Settings(
        app_env="test",
        ai_provider="mock",
        database_path="data/test.db",
        reports_dir="reports",
        github_token=None,
        llm_timeout=30.0,
        max_concurrent_analyses=1,
        _env_file=None,
    )


# --------------------------------------------------------------------- #
# GitHub client: timeout and connection retry
# --------------------------------------------------------------------- #
def test_github_timeout_retries_then_fails():
    """httpx.TimeoutException is retried MAX_RETRIES times, then raises."""
    client = GitHubClient(settings=_settings())
    calls: list[int] = []

    def fake_request(*a, **kw):
        calls.append(1)
        raise httpx.ReadTimeout("timed out")

    with (
        patch.object(client._http, "request", side_effect=fake_request),
        patch("app.github_integration.client.time.sleep"),
    ):
        with pytest.raises(GitHubAPIError, match="timed out"):
            client.get("/repos/test/test")

    assert len(calls) == 3  # MAX_RETRIES


def test_github_connect_error_retries_then_fails():
    """httpx.ConnectError is retried MAX_RETRIES times, then raises."""
    client = GitHubClient(settings=_settings())
    calls: list[int] = []

    def fake_request(*a, **kw):
        calls.append(1)
        raise httpx.ConnectError("connection refused")

    with (
        patch.object(client._http, "request", side_effect=fake_request),
        patch("app.github_integration.client.time.sleep"),
    ):
        with pytest.raises(GitHubAPIError, match="connection failed"):
            client.get("/repos/test/test")

    assert len(calls) == 3


def test_github_timeout_succeeds_on_retry():
    """First two calls time out, third succeeds."""
    client = GitHubClient(settings=_settings())
    responses = [
        httpx.Response(200, json={"full_name": "test/test"}),
    ]
    call_count = 0

    def fake_request(*a, **kw):
        nonlocal call_count
        call_count += 1
        if call_count <= 2:
            raise httpx.ReadTimeout("timed out")
        return responses[0]

    with (
        patch.object(client._http, "request", side_effect=fake_request),
        patch("app.github_integration.client.time.sleep"),
    ):
        result = client.get("/repos/test/test")

    assert result["full_name"] == "test/test"
    assert call_count == 3


def test_github_connect_error_succeeds_on_retry():
    """First call fails with ConnectError, second succeeds."""
    client = GitHubClient(settings=_settings())
    call_count = 0

    def fake_request(*a, **kw):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json={"ok": True})

    with (
        patch.object(client._http, "request", side_effect=fake_request),
        patch("app.github_integration.client.time.sleep"),
    ):
        result = client.get("/repos/test/test")

    assert result == {"ok": True}
    assert call_count == 2


# --------------------------------------------------------------------- #
# LLM provider: timeout, quota, malformed responses
# --------------------------------------------------------------------- #
def test_gemini_timeout_raises_llm_error():
    """A timeout in GeminiProvider.complete raises LLMError."""
    provider = GeminiProvider(api_key="test-key", timeout=0.001)
    with patch.object(provider._http, "post", side_effect=httpx.ReadTimeout("slow")):
        with pytest.raises(LLMError, match="request failed"):
            provider.complete("sys", "user")


def test_gemini_quota_error_raises_llm_error():
    """A 429 from Gemini raises LLMError with the status code."""
    provider = GeminiProvider(api_key="test-key")
    resp = httpx.Response(429, json={"error": {"message": "quota exceeded"}})
    with patch.object(provider._http, "post", return_value=resp):
        with pytest.raises(LLMError, match="429"):
            provider.complete("sys", "user")


def test_gemini_malformed_json_raises_llm_error():
    """A non-JSON response from Gemini raises LLMError."""
    provider = GeminiProvider(api_key="test-key")
    resp = httpx.Response(200, text="not json")
    with patch.object(provider._http, "post", return_value=resp):
        with pytest.raises(LLMError, match="malformed JSON"):
            provider.complete("sys", "user")


def test_gemini_empty_response_raises_llm_error():
    """A 200 with no candidates raises LLMError."""
    provider = GeminiProvider(api_key="test-key")
    payload = {"candidates": [], "usageMetadata": {}}
    resp = httpx.Response(200, json=payload)
    with patch.object(provider._http, "post", return_value=resp):
        with pytest.raises(LLMError, match="empty response"):
            provider.complete("sys", "user")


def test_groq_timeout_raises_llm_error():
    """A timeout in GroqProvider.complete raises LLMError."""
    provider = GroqProvider(api_key="test-key", timeout=0.001)
    with patch.object(provider._http, "post", side_effect=httpx.ReadTimeout("slow")):
        with pytest.raises(LLMError, match="request failed"):
            provider.complete("sys", "user")


def test_groq_quota_error_raises_llm_error():
    """A 429 from Groq raises LLMError."""
    provider = GroqProvider(api_key="test-key")
    resp = httpx.Response(429, json={"error": {"message": "rate limited"}})
    with patch.object(provider._http, "post", return_value=resp):
        with pytest.raises(LLMError, match="429"):
            provider.complete("sys", "user")


def test_groq_missing_choices_raises_llm_error():
    """A Groq response missing 'choices' raises LLMError."""
    provider = GroqProvider(api_key="test-key")
    payload = {"usage": {}}
    resp = httpx.Response(200, json=payload)
    with patch.object(provider._http, "post", return_value=resp):
        with pytest.raises(LLMError, match="missing choices"):
            provider.complete("sys", "user")


def test_groq_empty_content_raises_llm_error():
    """A Groq response with empty message content raises LLMError."""
    provider = GroqProvider(api_key="test-key")
    payload = {"choices": [{"message": {"content": "  "}}], "usage": {}}
    resp = httpx.Response(200, json=payload)
    with patch.object(provider._http, "post", return_value=resp):
        with pytest.raises(LLMError, match="empty response"):
            provider.complete("sys", "user")


def test_groq_valid_response_returns_result():
    """A well-formed Groq response produces an LLMResult."""
    from app.llm.base import LLMResult

    provider = GroqProvider(api_key="test-key")
    payload = {
        "choices": [{"message": {"content": '{"findings": []}'}}],
        "usage": {"total_tokens": 10},
    }
    resp = httpx.Response(200, json=payload)
    with patch.object(provider._http, "post", return_value=resp):
        result = provider.complete("sys", "user")
    assert isinstance(result, LLMResult)
    assert result.provider == "groq"
    assert "findings" in result.text


# --------------------------------------------------------------------- #
# Adaption provider: timeout, quota, malformed, valid responses
# --------------------------------------------------------------------- #
def test_adaption_timeout_raises_llm_error():
    """A timeout in AdaptionProvider.complete raises LLMError."""
    provider = AdaptionProvider(api_key="test-key", timeout=0.001)
    with patch.object(provider._http, "post", side_effect=httpx.ReadTimeout("slow")):
        with pytest.raises(LLMError, match="request failed"):
            provider.complete("sys", "user")


def test_adaption_quota_error_raises_llm_error():
    """A 429 from Adaption raises LLMError with the status code."""
    provider = AdaptionProvider(api_key="test-key")
    resp = httpx.Response(429, json={"error": {"message": "rate limited"}})
    with patch.object(provider._http, "post", return_value=resp):
        with pytest.raises(LLMError, match="429"):
            provider.complete("sys", "user")


def test_adaption_malformed_json_raises_llm_error():
    """A non-JSON response from Adaption raises LLMError."""
    provider = AdaptionProvider(api_key="test-key")
    resp = httpx.Response(200, text="not json")
    with patch.object(provider._http, "post", return_value=resp):
        with pytest.raises(LLMError, match="malformed JSON"):
            provider.complete("sys", "user")


def test_adaption_empty_response_raises_llm_error():
    """A 200 with no output_text and no output parts raises LLMError."""
    provider = AdaptionProvider(api_key="test-key")
    payload = {"id": "resp_1", "object": "response", "output": []}
    resp = httpx.Response(200, json=payload)
    with patch.object(provider._http, "post", return_value=resp):
        with pytest.raises(LLMError, match="empty response"):
            provider.complete("sys", "user")


def test_adaption_refusal_only_raises_llm_error():
    """A response containing only a refusal part raises LLMError."""
    provider = AdaptionProvider(api_key="test-key")
    payload = {
        "id": "resp_1",
        "object": "response",
        "refusal": "I cannot answer that request.",
        "output": [],
    }
    resp = httpx.Response(200, json=payload)
    with patch.object(provider._http, "post", return_value=resp):
        with pytest.raises(LLMError, match="refusal"):
            provider.complete("sys", "user")


def test_adaption_valid_output_text_returns_result():
    """A well-formed Adaption response with output_text produces an LLMResult."""
    from app.llm.base import LLMResult

    provider = AdaptionProvider(api_key="test-key")
    payload = {
        "id": "resp_1",
        "object": "response",
        "output_text": '{"findings": []}',
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }
    resp = httpx.Response(200, json=payload)
    with patch.object(provider._http, "post", return_value=resp):
        result = provider.complete("sys", "user")
    assert isinstance(result, LLMResult)
    assert result.provider == "adaption"
    assert "findings" in result.text
    assert result.usage == {"input_tokens": 10, "output_tokens": 5}


def test_adaption_fallback_output_parts():
    """When output_text is absent, text is extracted from output content blocks."""
    provider = AdaptionProvider(api_key="test-key")
    payload = {
        "id": "resp_1",
        "object": "response",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": '{"findings": ["a"]}'}],
            }
        ],
        "usage": {},
    }
    resp = httpx.Response(200, json=payload)
    with patch.object(provider._http, "post", return_value=resp):
        result = provider.complete("sys", "user")
    assert result.text == '{"findings": ["a"]}'


def test_adaption_http_error_raises_llm_error():
    """A 500 from Adaption raises LLMError with the status code."""
    provider = AdaptionProvider(api_key="test-key")
    resp = httpx.Response(500, text="internal error")
    with patch.object(provider._http, "post", return_value=resp):
        with pytest.raises(LLMError, match="500"):
            provider.complete("sys", "user")


def test_factory_adaption_passes_llm_timeout():
    """The factory passes settings.llm_timeout to AdaptionProvider."""
    settings = _settings()
    settings.adaption_api_key = "fake-key"
    settings.ai_provider = "adaption"
    settings.llm_timeout = 42.0

    provider = build_provider(settings)
    assert isinstance(provider, AdaptionProvider)
    assert provider._timeout == 42.0


def test_factory_passes_llm_timeout():
    """The factory passes settings.llm_timeout to Gemini/Groq providers."""
    settings = _settings()
    settings.gemini_api_key = "fake-key"
    settings.ai_provider = "gemini"
    settings.llm_timeout = 42.0

    provider = build_provider(settings)
    assert isinstance(provider, GeminiProvider)
    assert provider._timeout == 42.0


def test_factory_groq_passes_llm_timeout():
    settings = _settings()
    settings.groq_api_key = "fake-key"
    settings.ai_provider = "groq"
    settings.llm_timeout = 55.0

    provider = build_provider(settings)
    assert isinstance(provider, GroqProvider)
    assert provider._timeout == 55.0


# --------------------------------------------------------------------- #
# Max concurrent analyses
# --------------------------------------------------------------------- #
def test_max_concurrent_analyses_semaphore():
    """Only max_concurrent_analyses analyses run simultaneously."""
    import os
    import tempfile

    from app.llm import MockProvider
    from app.services.analysis_service import AnalysisService
    from app.storage import ReportStore, RunStore
    from app.storage import database as db_module

    tmp = tempfile.mkdtemp(prefix="gitshield-conv-")
    settings = Settings(
        app_env="test",
        ai_provider="mock",
        database_path=os.path.join(tmp, "db.sqlite"),
        reports_dir=os.path.join(tmp, "reports"),
        github_token=None,
        max_concurrent_analyses=1,
        _env_file=None,
    )
    db = db_module.init_db(settings=settings, path=settings.database_path)
    service = AnalysisService(
        settings=settings,
        provider=MockProvider(),
        github=MagicMock(),
        runs=RunStore(db),
        reports=ReportStore(db),
    )

    assert service._concurrency_semaphore is not None
    # The semaphore should have 1 slot
    acquired = service._concurrency_semaphore.acquire(blocking=False)
    assert acquired is True
    # Second acquire should fail (no slots left)
    acquired2 = service._concurrency_semaphore.acquire(blocking=False)
    assert acquired2 is False
    service._concurrency_semaphore.release()


# --------------------------------------------------------------------- #
# SQLite DB-lock retry
# --------------------------------------------------------------------- #
class _FlakyConn:
    """Wraps a real sqlite3.Connection and injects 'locked' errors."""

    def __init__(self, real: sqlite3.Connection, fail_count: int) -> None:
        self._real = real
        self._fail_count = fail_count
        self._calls = 0

    def execute(self, *a: Any, **kw: Any) -> Any:
        self._calls += 1
        if self._calls <= self._fail_count:
            raise sqlite3.OperationalError("database is locked")
        return self._real.execute(*a, **kw)

    def commit(self) -> None:
        return self._real.commit()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


def test_db_lock_retry_succeeds():
    """A transient 'locked' error is retried and the write succeeds."""
    import os
    import tempfile

    from app.storage.database import Database

    tmp = tempfile.mkdtemp(prefix="gitshield-dbl-")
    db_path = os.path.join(tmp, "test.db")
    db = Database(db_path)

    # Replace the connection with a proxy that fails the first execute call.
    flaky = _FlakyConn(db._conn, fail_count=1)
    db._conn = flaky  # type: ignore[assignment]

    with patch("app.storage.database.time.sleep"):
        db.create_run({"id": "run1", "owner": "o", "name": "n"})

    assert flaky._calls >= 2  # at least one retry happened
    db.close()


def test_db_lock_retry_exhausts():
    """After MAX retries, the OperationalError is re-raised."""
    import os
    import tempfile

    from app.storage.database import Database

    tmp = tempfile.mkdtemp(prefix="gitshield-dbl2-")
    db_path = os.path.join(tmp, "test.db")
    db = Database(db_path)

    # Fail every execute call (more than _DB_LOCK_RETRIES).
    flaky = _FlakyConn(db._conn, fail_count=999)
    db._conn = flaky  # type: ignore[assignment]

    with patch("app.storage.database.time.sleep"):
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            db.create_run({"id": "run2", "owner": "o", "name": "n"})

    assert flaky._calls == Database._DB_LOCK_RETRIES
    db.close()
