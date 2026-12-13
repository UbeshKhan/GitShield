"""LogGuard must follow the configured database, never silently fall back.

A production deployment may configure the database through the bare
``DATABASE_URL``, the prefixed ``GITSHIELD_DATABASE_URL`` or LogGuard's own
``LOGGUARD_DATABASE_URL``. Every form (including ``postgres://`` and
``postgresql+psycopg://``) has to resolve to that URL. A prefixed PostgreSQL
URL must never be wrapped in ``sqlite:///`` or replaced by ``logguard.db``.
"""

from __future__ import annotations

import pytest

_ENV_KEYS = (
    "LOGGUARD_DATABASE_URL",
    "DATABASE_URL",
    "GITSHIELD_DATABASE_URL",
    "GITSHIELD_DATABASE_PATH",
)


def _resolve(monkeypatch, **env: str) -> str:
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    from app.logguard.config import get_settings

    get_settings.cache_clear()
    try:
        return get_settings().database_url
    finally:
        get_settings.cache_clear()


def test_prefixed_postgres_url_is_used(monkeypatch):
    url = "postgresql://user:pass@db.example.co:5432/postgres"
    assert _resolve(monkeypatch, GITSHIELD_DATABASE_URL=url) == url


def test_logguard_postgres_scheme_is_not_turned_into_a_sqlite_path(monkeypatch):
    resolved = _resolve(
        monkeypatch, LOGGUARD_DATABASE_URL="postgres://user:pass@db.example.co:5432/postgres"
    )
    assert resolved == "postgresql://user:pass@db.example.co:5432/postgres"


def test_logguard_psycopg_url_is_kept(monkeypatch):
    url = "postgresql+psycopg://user:pass@db.example.co:5432/postgres"
    assert _resolve(monkeypatch, LOGGUARD_DATABASE_URL=url) == url


def test_url_wins_over_a_sqlite_path(monkeypatch):
    url = "postgresql://user:pass@db.example.co:5432/postgres"
    assert (
        _resolve(
            monkeypatch,
            GITSHIELD_DATABASE_URL=url,
            GITSHIELD_DATABASE_PATH="data/gitshield.db",
        )
        == url
    )


def test_sqlite_path_still_places_logguard_beside_it(monkeypatch):
    resolved = _resolve(monkeypatch, GITSHIELD_DATABASE_PATH="data/gitshield.db")
    assert resolved.replace("\\", "/").endswith("data/logguard.db")
    assert resolved.startswith("sqlite:///")


@pytest.mark.parametrize("url_key", ["LOGGUARD_DATABASE_URL", "DATABASE_URL", "GITSHIELD_DATABASE_URL"])
def test_all_url_variables_are_honoured(monkeypatch, url_key):
    url = "postgresql://user:pass@db.example.co:5432/postgres"
    assert _resolve(monkeypatch, **{url_key: url}) == url


def test_prefixed_url_wins_over_bare_url(monkeypatch):
    """Match the core app, which prefers GITSHIELD_DATABASE_URL."""
    prefixed = "postgresql://prefixed@db.example.co:5432/postgres"
    assert (
        _resolve(
            monkeypatch,
            GITSHIELD_DATABASE_URL=prefixed,
            DATABASE_URL="postgresql://bare@db.example.co:5432/postgres",
        )
        == prefixed
    )


def test_logguard_specific_url_wins_over_gitshield(monkeypatch):
    logguard_url = "postgresql://logguard@db.example.co:5432/postgres"
    assert (
        _resolve(
            monkeypatch,
            LOGGUARD_DATABASE_URL=logguard_url,
            GITSHIELD_DATABASE_URL="postgresql://core@db.example.co:5432/postgres",
        )
        == logguard_url
    )
