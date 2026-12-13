"""Provider factory.

Selects the concrete :class:`LLMProvider` based on configuration. The
effective provider is resolved by :meth:`Settings.effective_provider`, which
automatically degrades to the fully functional mock provider when the
selected provider has no API key.

A runtime override stored in the ``runtime_settings`` database table takes
precedence over the environment-variable setting, allowing the user to
switch providers from the UI without restarting the backend.
"""

from __future__ import annotations

import logging

from ..config import Settings, get_settings
from ..storage import get_db
from .adaption import AdaptionProvider
from .base import LLMProvider, ProviderUnavailableError
from .gemini import GeminiProvider
from .groq import GroqProvider
from .mock import MockProvider

logger = logging.getLogger(__name__)


def _resolve_provider_name(settings: Settings, name: str | None = None) -> str:
    """Resolve the provider to use, checking the runtime override first.

    Priority:
    1. Explicit ``name`` argument (from API request).
    2. ``runtime_settings`` table (user selection persisted via PUT /settings).
    3. ``Settings.effective_provider()`` (env-var based).
    """
    if name:
        return name.lower()

    # Check DB for a user-persisted provider selection
    try:
        db = get_db()
        stored = db.get_setting("ai_provider")
        if stored:
            known = {"gemini", "groq", "mock", "adaption"}
            if stored in known:
                return stored
    except Exception:  # noqa: BLE001
        # DB not available (e.g. during early startup); fall through
        pass

    return settings.effective_provider().lower()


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
    provider_name = _resolve_provider_name(settings, name)

    known = {"gemini", "groq", "mock", "adaption"}
    if provider_name not in known:
        raise ValueError(f"Unknown AI provider {provider_name!r}; expected one of {sorted(known)}")
    model = settings.resolved_model(provider_name)

    if provider_name == "mock":
        return MockProvider(model=model or "mock-heuristic-v1")

    key = settings.api_key_for(provider_name)
    if not key:
        if provider_name == "adaption":
            # Adaption is an explicit choice: never degrade to mock silently.
            raise ProviderUnavailableError(
                "Adaption is selected, but GITSHIELD_ADAPTION_API_KEY is not set "
                "on the backend. Set the key and restart, or select another provider."
            )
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
