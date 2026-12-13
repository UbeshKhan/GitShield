"""LLM provider abstraction.

Provides a common :class:`LLMProvider` interface and a factory that selects
the concrete provider from settings. The **mock** provider is fully
functional offline; :mod:`gemini` and :mod:`groq` use lightweight
:mod:`httpx` calls to their respective public APIs.

Architecture adapted from the Apache-2.0 devops-incident-agent project.
"""

from .adaption import AdaptionProvider
from .base import LLMError, LLMProvider, LLMResult, ProviderUnavailableError
from .factory import available_providers, build_provider
from .gemini import GeminiProvider
from .groq import GroqProvider
from .mock import MockProvider

__all__ = [
    "LLMProvider",
    "LLMError",
    "LLMResult",
    "ProviderUnavailableError",
    "GeminiProvider",
    "GroqProvider",
    "MockProvider",
    "AdaptionProvider",
    "build_provider",
    "available_providers",
]
