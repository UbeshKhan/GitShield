"""Application configuration.

All settings are read from environment variables (and an optional ``.env``
file). Every integration is optional: with no API keys configured the
application runs in fully functional *mock* mode, so it works out of the box
on modest hardware.

Adapted from the Apache-2.0 devops-incident-agent project.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

#: Allowed AI provider identifiers.
AIProviderName = Literal["gemini", "groq", "mock"]

#: Default model per provider, used when no explicit model is configured.
DEFAULT_MODELS: dict[str, str] = {
    "gemini": "gemini-2.0-flash",
    "groq": "llama-3.3-70b-versatile",
    "mock": "mock-heuristic-v1",
}

#: File-size ceiling used by the mock heuristic provider, in characters.
MAX_ANALYZE_CHARS = 48_000


class Settings(BaseSettings):
    """Typed application settings loaded from the environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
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
    ai_provider: AIProviderName = "mock"
    ai_model: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str = DEFAULT_MODELS["gemini"]
    groq_api_key: str | None = None
    groq_model: str = DEFAULT_MODELS["groq"]
    #: Endpoint overrides (mainly useful in tests and air-gapped setups).
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    groq_base_url: str = "https://api.groq.com/openai/v1"

    # ---- GitHub ----
    github_token: str | None = None
    github_api_base: str = "https://api.github.com"
    github_max_files: int = 150
    github_max_file_size_kb: int = 1024
    github_timeout: float = 20.0

    # ---- Storage ----
    database_path: str = "data/gitshield.db"
    reports_dir: str = "reports"

    # ------------------------------------------------------------------ #
    # Derived helpers
    # ------------------------------------------------------------------ #
    def api_key_for(self, provider: str) -> str | None:
        """Return the API key for ``provider`` (or ``None``)."""
        return {"gemini": self.gemini_api_key, "groq": self.groq_api_key}.get(provider)

    def resolved_model(self, provider: str | None = None) -> str:
        """Return the concrete model to use for the effective provider."""
        eff = provider or self.effective_provider()
        if self.ai_model:
            return self.ai_model
        if eff == "gemini":
            return self.gemini_model
        if eff == "groq":
            return self.groq_model
        return DEFAULT_MODELS["mock"]

    def effective_provider(self) -> str:
        """Provider that will actually be used.

        Falls back to ``mock`` when the configured provider has no API key
        available — this keeps the app functional in development and CI.
        """
        if self.ai_provider == "mock":
            return "mock"
        if not self.api_key_for(self.ai_provider):
            return "mock"
        return self.ai_provider

    def allowed_cors_origins(self) -> list[str]:
        """CORS origins as a list."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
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
