"""Application configuration.

All settings are read from environment variables (and an optional ``.env``
file). Adaption is the product default. Gemini and Groq use per-user keys
stored through the authenticated settings API; the mock provider remains
available for local development and tests when explicitly selected.

Adapted from the Apache-2.0 devops-incident-agent project.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: Allowed AI provider identifiers.
AIProviderName = Literal["gemini", "groq", "mock", "adaption"]

#: Default model per provider, used when no explicit model is configured.
DEFAULT_MODELS: dict[str, str] = {
    "gemini": "gemini-2.0-flash",
    "groq": "llama-3.3-70b-versatile",
    "adaption": "deepseek-v4-flash",
    "mock": "mock-heuristic-v1",
}

#: File-size ceiling used by the mock heuristic provider, in characters.
MAX_ANALYZE_CHARS = 48_000


#: Bare environment-variable names documented in ``.env.example``, the
#: ``Dockerfile`` and ``docker-compose.yml`` (no ``GITSHIELD_`` prefix).
#: The ``Settings`` model reads ``GITSHIELD_``-prefixed variables, so the
#: :func:`_apply_bare_env_fallbacks` step maps each documented bare name to
#: its prefixed equivalent. This lets a deployment use either convention
#: without editing the code, and the prefixed form always wins when both
#: are present (backward compatible).
_BARE_ENV_FALLBACKS: dict[str, str] = {
    "APP_ENV": "GITSHIELD_APP_ENV",
    "DEBUG": "GITSHIELD_DEBUG",
    "CORS_ORIGINS": "GITSHIELD_CORS_ORIGINS",
    "AI_PROVIDER": "GITSHIELD_AI_PROVIDER",
    "AI_MODEL": "GITSHIELD_AI_MODEL",
    "GEMINI_API_KEY": "GITSHIELD_GEMINI_API_KEY",
    "GEMINI_MODEL": "GITSHIELD_GEMINI_MODEL",
    "GROQ_API_KEY": "GITSHIELD_GROQ_API_KEY",
    "GROQ_MODEL": "GITSHIELD_GROQ_MODEL",
    "ADAPTION_API_KEY": "GITSHIELD_ADAPTION_API_KEY",
    "ADAPTION_MODEL": "GITSHIELD_ADAPTION_MODEL",
    "ADAPTION_BASE_URL": "GITSHIELD_ADAPTION_BASE_URL",
    "GITHUB_TOKEN": "GITSHIELD_GITHUB_TOKEN",
    "GITHUB_MAX_FILES": "GITSHIELD_GITHUB_MAX_FILES",
    "GITHUB_MAX_FILE_SIZE_KB": "GITSHIELD_GITHUB_MAX_FILE_SIZE_KB",
    "DATABASE_PATH": "GITSHIELD_DATABASE_PATH",
    "DATABASE_URL": "GITSHIELD_DATABASE_URL",
    "REPORTS_DIR": "GITSHIELD_REPORTS_DIR",
    "CREDENTIAL_ENCRYPTION_KEY": "GITSHIELD_CREDENTIAL_ENCRYPTION_KEY",
    "API_AUTH_KEY": "GITSHIELD_API_AUTH_KEY",
    "SUPABASE_URL": "GITSHIELD_SUPABASE_URL",
    "SUPABASE_ANON_KEY": "GITSHIELD_SUPABASE_ANON_KEY",
    "SUPABASE_JWT_SECRET": "GITSHIELD_SUPABASE_JWT_SECRET",
    "SUPABASE_JWT_AUDIENCE": "GITSHIELD_SUPABASE_JWT_AUDIENCE",
}


def _apply_bare_env_fallbacks() -> None:
    """Expose documented bare env names to the ``GITSHIELD_``-prefixed model.

    For each bare name that is set in the environment and whose ``GITSHIELD_``
    equivalent is *not* already set, copy the bare value into the prefixed
    variable. Idempotent and additive: it never clears or overrides an
    explicitly prefixed value.
    """
    import os

    for bare, prefixed in _BARE_ENV_FALLBACKS.items():
        if prefixed in os.environ:
            continue  # explicit prefixed value always wins
        bare_val = os.environ.get(bare)
        if bare_val:
            os.environ[prefixed] = bare_val


class Settings(BaseSettings):
    """Typed application settings loaded from the environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        # ``utf-8-sig`` tolerates a byte-order mark, which Windows editors and
        # PowerShell's ``Out-File``/``Add-Content`` add to a file. With plain
        # ``utf-8`` the BOM sticks to the first key name and that key is ignored.
        env_file_encoding="utf-8-sig",
        extra="ignore",
        case_sensitive=False,
        env_prefix="GITSHIELD_",
    )

    # ---- App ----
    app_env: Literal["development", "production", "test"] = "development"
    debug: bool = False
    log_level: str = "INFO"
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: str = Field(
        default="http://localhost:3000,http://localhost:5173",
        description="Comma-separated list of allowed CORS origins",
    )

    # ---- AI provider ----
    #: Adaption is the product default; its key is backend-only.
    ai_provider: AIProviderName = "adaption"
    ai_model: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str = DEFAULT_MODELS["gemini"]
    groq_api_key: str | None = None
    groq_model: str = DEFAULT_MODELS["groq"]
    #: Endpoint overrides (mainly useful in tests and air-gapped setups).
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    adaption_api_key: str | None = None
    adaption_model: str = DEFAULT_MODELS["adaption"]
    adaption_base_url: str = "https://api.prod.adaptionlabs.ai"
    #: Master secret used to encrypt user-supplied Gemini/Groq keys at rest.
    #: Never sent to the frontend. Required before a user can save a key.
    credential_encryption_key: str | None = None
    #: Request timeout (seconds) applied to LLM provider HTTP calls.
    llm_timeout: float = 60.0
    #: Maximum number of analyses that may run concurrently.
    max_concurrent_analyses: int = 1

    # ---- GitHub ----
    github_token: str | None = None
    github_api_base: str = "https://api.github.com"
    github_max_files: int = 150
    github_max_file_size_kb: int = 1024
    github_timeout: float = 20.0

    # ---- Storage ----
    #: SQLite file used when ``database_url`` is not set (local development).
    database_path: str = "data/gitshield.db"
    #: Full SQLAlchemy-style URL, e.g. a Supabase PostgreSQL connection string.
    #: When set, it takes precedence over ``database_path``.
    database_url: str | None = None
    reports_dir: str = "reports"

    # ---- Supabase Auth ----
    #: Project URL, e.g. https://abcdefgh.supabase.co. Used for the JWT issuer
    #: and the JWKS endpoint. The anon key is published; the service-role key
    #: must never be placed in the frontend.
    supabase_url: str | None = None
    supabase_anon_key: str | None = None
    #: Legacy Supabase JWT signing secret (HS256). Optional: asymmetric keys
    #: from the project JWKS are preferred and need no secret.
    supabase_jwt_secret: str | None = None
    supabase_jwt_audience: str = "authenticated"
    #: Seconds to cache the project JWKS.
    supabase_jwks_cache_seconds: int = 600

    # ---- Internal service auth ----
    #: Shared key for internal LogGuard write endpoints only. It is NOT a
    #: customer login mechanism.
    api_auth_key: str | None = None

    # ---- Rate limiting ----
    #: Max requests per minute for POST /analysis/start (0 disables).
    rate_limit_per_minute: int = 10
    #: Max request body size in bytes (default 1 MB).
    max_request_body_bytes: int = 1_048_576

    # ---- Code intelligence ----
    #: Maximum number of files to index for symbol extraction.
    code_intel_max_files: int = 150
    #: Number of lines of context before/after a target line.
    code_intel_context_lines: int = 5
    #: Maximum characters for a single context block in prompts.
    code_intel_max_context_chars: int = 6000
    #: Enable the code intelligence layer (set false to disable entirely).
    code_intel_enabled: bool = True

    # ---- GitHub retry ----
    #: Max retry attempts for transient GitHub API failures.
    github_max_retries: int = 3

    @field_validator("database_path", "reports_dir")
    @classmethod
    def _validate_path(cls, v: str, info) -> str:
        """Reject path traversal in configurable file paths."""
        import os
        from pathlib import PurePosixPath, PureWindowsPath

        # Normalize and reject any path that resolves to a parent directory.
        resolved = os.path.normpath(v)
        for part in PurePosixPath(resolved).parts + PureWindowsPath(resolved).parts:
            if part == "..":
                raise ValueError(f"{info.field_name}: path traversal '..' is not allowed")
        # Also reject absolute paths that reference system directories.
        if os.path.isabs(resolved):
            if re.match(r"^(C:\\Windows|/etc|/usr|/bin)", resolved):
                raise ValueError(f"{info.field_name}: system path not allowed")
        return v

    # ------------------------------------------------------------------ #
    # Derived helpers
    # ------------------------------------------------------------------ #
    def api_key_for(self, provider: str) -> str | None:
        """Return the API key for ``provider`` (or ``None``)."""
        return {
            "gemini": self.gemini_api_key,
            "groq": self.groq_api_key,
            "adaption": self.adaption_api_key,
        }.get(provider)

    def resolved_model(self, provider: str | None = None) -> str:
        """Return the concrete model to use for the effective provider."""
        eff = provider or self.effective_provider()
        if self.ai_model:
            return self.ai_model
        if eff == "gemini":
            return self.gemini_model
        if eff == "groq":
            return self.groq_model
        if eff == "adaption":
            return self.adaption_model
        return DEFAULT_MODELS["mock"]

    def effective_provider(self) -> str:
        """Provider that will actually be used.

        This never degrades to ``mock``: if the selected provider is missing
        credentials, provider construction fails with a clear error instead of
        silently changing engines.
        """
        return self.ai_provider

    def allowed_cors_origins(self) -> list[str]:
        """CORS origins as a list."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def storage_url(self) -> str:
        """Database URL to open: ``database_url`` wins over the SQLite path."""
        return self.database_url or self.database_path

    def supabase_issuer(self) -> str | None:
        """Expected ``iss`` claim for Supabase access tokens."""
        if not self.supabase_url:
            return None
        return self.supabase_url.rstrip("/") + "/auth/v1"

    def supabase_jwks_url(self) -> str | None:
        """Supabase project JWKS endpoint."""
        issuer = self.supabase_issuer()
        return issuer + "/.well-known/jwks.json" if issuer else None


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    _apply_bare_env_fallbacks()
    return Settings()


def normalize_owner_name(owner: str, name: str) -> tuple[str, str]:
    """Validate and normalize a GitHub owner/name pair.

    Rejects empty values, "..", and any value that is not a legal GitHub
    identifier, so the result is safe to interpolate into API URLs.
    """
    for value in (owner, name):
        if value is None:
            raise ValueError("owner/name must not be empty")
        v = str(value).strip()
        if not v or v in (".", ".."):
            raise ValueError("owner/name must not be empty or '..'")
        # A legal identifier has at least one alphanumeric character.
        if not any(c.isalnum() for c in v):
            raise ValueError(f"owner/name {v!r} contains no alphanumeric characters")
    pattern = re.compile(r"^[A-Za-z0-9_.-]+$")
    if not pattern.fullmatch(owner) or not pattern.fullmatch(name):
        raise ValueError("owner/name contain invalid characters")
    return owner.lower(), name.lower()
