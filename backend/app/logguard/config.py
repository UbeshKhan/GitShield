"""LogGuard settings adapter (GitShield integration).

Preserves the frozen Settings surface exactly (same field names, same
defaults, same env-var names as standalone LogGuard) so that no frozen
contract or threshold changes. On top of that it layers GitShield
integrations so the two products share credentials without duplication:

- ``api_auth_key``: LOGGUARD env wins; falls back to the GitShield
  ``API_AUTH_KEY`` value (``GITSHIELD_API_AUTH_KEY`` / ``API_AUTH_KEY``).
- ``groq_api_key`` / ``groq_model``: LogGuard env wins; falls back to the
  GitShield Groq provider settings.
- ``database_url``: LogGuard env wins; falls back to the GitShield data
  directory (``logguard.db`` next to ``gitshield.db``).

Everything still comes from environment variables; nothing is hardcoded.
"""
from __future__ import annotations

import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Frozen Settings (same contract as standalone LogGuard config)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Auth: UUIDv4 API key for write operations (matrix A14).
    api_auth_key: str = ""

    # AI explainer (Phase 4; Groq provider).
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"

    # Detection thresholds (matrix §2.1 defaults; frozen).
    loss_threshold_pct: float = 0.05
    min_volume_threshold: int = 100
    absolute_loss_limit: int = 5
    filter_threshold_pct: float = 0.10
    delay_threshold_ms: int = 200
    dup_threshold_pct: float = 0.05

    # Disappearance detection thresholds (CP-14; additive — new env vars,
    # the frozen fields above are unchanged).
    silence_threshold_minutes: float = 15.0
    recent_window_minutes: float = 10.0
    baseline_window_minutes: float = 60.0
    volume_drop_threshold_pct: float = 0.5
    min_baseline_events: int = 20
    intermittent_min_gaps: int = 3
    intermittent_min_gap_minutes: float = 2.0

    # Pipeline discrepancy persistence and retention (CP-16.2; additive —
    # new env vars, every frozen field above is unchanged).
    #: Windows kept per (pipeline, source); older windows are deleted.
    discrepancy_max_windows_per_source: int = 2880
    #: Windows older than this (relative to the newest window) are deleted.
    #: Open discrepancies keep their windows: the age rule is skipped.
    discrepancy_window_retention_hours: float = 48.0
    #: Closed discrepancy state rows older than this are deleted.
    discrepancy_state_retention_days: float = 30.0

    # Cross-process write coordination (CP-16.3; additive).
    #: Seconds a worker waits for the pipeline write lock before giving up on
    #: the discrepancy work for that batch (the telemetry batch is kept).
    discrepancy_state_sync_timeout_seconds: float = 5.0
    #: Attempts for the serialized CP-15 transaction (lock contention retries).
    discrepancy_state_max_attempts: int = 3
    #: Base delay between attempts, in seconds (linear backoff).
    discrepancy_state_retry_delay_seconds: float = 0.05

    # Durable discrepancy processing jobs (CP-16.3.1; additive).
    #: Max processing attempts before a job is marked terminally failed.
    discrepancy_job_max_attempts: int = 5
    #: Seconds a claimed job lease is held before another worker may reclaim it.
    discrepancy_job_lease_seconds: float = 30.0
    #: Base retry delay in seconds (exponential backoff, capped).
    discrepancy_job_retry_delay_seconds: float = 1.0
    #: Maximum retry delay in seconds.
    discrepancy_job_retry_max_delay_seconds: float = 60.0
    #: Max jobs drained per inline drain pass (bounded; 0 disables inline drain).
    discrepancy_job_drain_limit: int = 20

    # Storage (Alembic is the only migration path, matrix A2).
    database_url: str = ""


def _gitshield_fallbacks() -> dict:
    """Read the GitShield-prefixed env vars used as integration fallbacks.

    GitShield's own Settings reads both bare names (via its
    ``_apply_bare_env_fallbacks``) and ``GITSHIELD_``-prefixed names, so we
    check the prefixed form first, then the bare form.
    """
    def pick(bare: str, prefixed: str) -> str:
        return os.environ.get(prefixed, "") or os.environ.get(bare, "")

    return {
        "api_auth_key": pick("API_AUTH_KEY", "GITSHIELD_API_AUTH_KEY"),
        "groq_api_key": pick("GROQ_API_KEY", "GITSHIELD_GROQ_API_KEY"),
        "groq_model": pick("GROQ_MODEL", "GITSHIELD_GROQ_MODEL"),
        # Precedence mirrors the core app: the LogGuard-specific override wins,
        # then the prefixed GitShield URL, then the bare DATABASE_URL, and
        # finally GITSHIELD_DATABASE_PATH (a path we derive logguard.db from
        # below). The prefixed URL must be checked: a production deployment may
        # set only GITSHIELD_DATABASE_URL, and ignoring it would silently keep
        # LogGuard on local SQLite while the core app uses PostgreSQL.
        "database_url": (
            os.environ.get("LOGGUARD_DATABASE_URL", "")
            or os.environ.get("GITSHIELD_DATABASE_URL", "")
            or os.environ.get("DATABASE_URL", "")
            or os.environ.get("GITSHIELD_DATABASE_PATH", "")
        ),
    }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached Settings instance, layered with GitShield fallbacks.

    LogGuard's own env values always win; the GitShield values only fill in
    gaps. Thresholds are never overridden by the integration layer.
    """
    s = Settings()
    fb = _gitshield_fallbacks()
    if not s.api_auth_key and fb["api_auth_key"]:
        s.api_auth_key = fb["api_auth_key"]
    if not s.groq_api_key and fb["groq_api_key"]:
        s.groq_api_key = fb["groq_api_key"]
    if s.groq_model == "openai/gpt-oss-120b" and fb["groq_model"]:
        s.groq_model = fb["groq_model"]
    if fb["database_url"]:
        # The resolved value may be a full URL (LOGGUARD_DATABASE_URL /
        # GITSHIELD_DATABASE_URL / DATABASE_URL) or a plain path
        # (GITSHIELD_DATABASE_PATH). Any scheme is accepted, including
        # ``postgres://`` and ``postgresql+psycopg://``: wrapping those in
        # ``sqlite:///`` would silently point LogGuard at a local file.
        from pathlib import Path

        db_path = fb["database_url"]
        if "://" in db_path:
            # Already a full SQLAlchemy URL.
            if db_path.startswith("postgres://"):
                db_path = "postgresql://" + db_path[len("postgres://") :]
            s.database_url = db_path
        elif "gitshield.db" in db_path:
            # GITSHIELD_DATABASE_PATH points at gitshield.db; place logguard.db beside it
            parent = Path(db_path).parent
            s.database_url = f"sqlite:///{parent / 'logguard.db'}"
        else:
            # Explicit path (e.g., test fixture) - convert to URL
            s.database_url = f"sqlite:///{db_path}"
    elif not s.database_url:
        # No environment override at all: local development default.
        s.database_url = "sqlite:///./logguard.db"
    return s


def reset_settings_cache() -> None:
    """Clear the cache (used by tests that change env vars)."""
    get_settings.cache_clear()
