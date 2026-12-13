"""Provider factory.

Selects the concrete :class:`LLMProvider` from an explicit provider name or
the configured default. A selected real provider never degrades to mock: if
its credential is missing, construction raises
:class:`ProviderUnavailableError` with a clear message.

User-supplied Gemini/Groq keys are passed in by the caller (the authenticated
settings/analysis dependency). The project's Adaption key is read only from
the backend environment.
"""

from __future__ import annotations

from ..config import Settings, get_settings
from .adaption import AdaptionProvider
from .base import LLMProvider, ProviderUnavailableError
from .gemini import GeminiProvider
from .groq import GroqProvider
from .mock import MockProvider

_KNOWN_PROVIDERS = {"gemini", "groq", "mock", "adaption"}

_MISSING_KEY_MESSAGES = {
    "gemini": (
        "Gemini is selected, but no Gemini API key is available for this "
        "account. Add your Gemini key in Settings."
    ),
    "groq": (
        "Groq is selected, but no Groq API key is available for this account. "
        "Add your Groq key in Settings."
    ),
    "adaption": (
        "Adaption is selected, but GITSHIELD_ADAPTION_API_KEY is not configured "
        "on the backend. Set the project's Adaption key and restart the service."
    ),
}


def _resolve_provider_name(settings: Settings, name: str | None = None) -> str:
    """Return the explicit provider name or the configured default."""
    if name:
        return name.lower()
    return settings.effective_provider().lower()


def build_provider(
    settings: Settings | None = None,
    name: str | None = None,
    api_key: str | None = None,
) -> LLMProvider:
    """Build an LLM provider.

    Args:
        settings: configuration; defaults to the cached app settings.
        name: provider name; defaults to the configured provider.
        api_key: per-user key for Gemini/Groq. When omitted, the backend
            environment key (if any) is used.

    Raises:
        ValueError: for an unknown provider name.
        ProviderUnavailableError: when a real provider has no credential.
    """
    settings = settings or get_settings()
    provider_name = _resolve_provider_name(settings, name)

    if provider_name not in _KNOWN_PROVIDERS:
        raise ValueError(
            f"Unknown AI provider {provider_name!r}; expected one of {sorted(_KNOWN_PROVIDERS)}"
        )
    model = settings.resolved_model(provider_name)

    if provider_name == "mock":
        return MockProvider(model=model or "mock-heuristic-v1")

    key = (api_key or "").strip() or settings.api_key_for(provider_name)
    if not key:
        raise ProviderUnavailableError(_MISSING_KEY_MESSAGES[provider_name])

    if provider_name == "gemini":
        return GeminiProvider(
            api_key=key,
            model=model,
            base_url=settings.gemini_base_url,
            timeout=settings.llm_timeout,
        )
    if provider_name == "adaption":
        return AdaptionProvider(
            api_key=key,
            model=model,
            base_url=settings.adaption_base_url,
            timeout=settings.llm_timeout,
        )
    # provider_name == "groq"
    return GroqProvider(
        api_key=key,
        model=model,
        base_url=settings.groq_base_url,
        timeout=settings.llm_timeout,
    )


def available_providers() -> list[str]:
    """All provider names the factory knows about."""
    return sorted(_KNOWN_PROVIDERS)
