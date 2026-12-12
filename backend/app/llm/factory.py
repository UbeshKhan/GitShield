"""Provider factory.

Selects the concrete :class:`LLMProvider` based on configuration. The
effective provider is resolved by :meth:`Settings.effective_provider`, which
automatically degrades to the fully functional mock provider when the
selected provider has no API key.
"""

from __future__ import annotations

import logging

from ..config import Settings, get_settings
from .adaption import AdaptionProvider
from .base import LLMProvider
from .gemini import GeminiProvider
from .groq import GroqProvider
from .mock import MockProvider

logger = logging.getLogger(__name__)


def build_provider(settings: Settings | None = None, name: str | None = None) -> LLMProvider:
    """Build an LLM provider by name.

    Args:
        settings: configuration; defaults to the cached app settings.
        name: provider name; defaults to the *effective* provider
            (i.e. falls back to ``mock`` when no API key is configured).

    Raises:
        ValueError: for an unknown provider name.
    """
    settings = settings or get_settings()
    provider_name = (name or settings.effective_provider()).lower()

    known = {"gemini", "groq", "mock", "adaption"}
    if provider_name not in known:
        raise ValueError(f"Unknown AI provider {provider_name!r}; expected one of {sorted(known)}")
    model = settings.resolved_model(provider_name)

    if provider_name == "mock":
        return MockProvider(model=model or "mock-heuristic-v1")

    key = settings.api_key_for(provider_name)
    if not key:
        logger.warning("Provider %r has no API key; falling back to mock", provider_name)
        return MockProvider(model="mock-heuristic-v1")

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
    return ["gemini", "groq", "mock", "adaption"]
