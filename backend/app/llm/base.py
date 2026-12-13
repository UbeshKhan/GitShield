"""Common LLM provider interface.

Every concrete provider implements :meth:`complete`. Agents call it with a
system prompt and a user prompt and get back raw text. The provider must
raise :class:`LLMError` for unrecoverable failures so callers can fall back
gracefully.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class LLMError(Exception):
    """Raised when a provider cannot produce a completion."""


class ProviderUnavailableError(LLMError):
    """Raised when a selected provider cannot be used at all.

    Unlike a normal :class:`LLMError`, this must not be swallowed by the
    agents' graceful-fallback paths: the user selected this provider, so the
    scan must fail with a clear message instead of silently using another
    engine.
    """


@dataclass
class LLMResult:
    """Structured outcome of a completion call."""

    text: str
    provider: str
    model: str
    truncated: bool = False
    usage: dict[str, Any] = field(default_factory=dict)
    raw: Any | None = None


class LLMProvider(ABC):
    """Interface every AI backend implements."""

    #: short identifier, e.g. "gemini", "groq", "mock"
    name: str = "base"

    def __init__(self, model: str = "") -> None:
        self.model = model

    # -- required ------------------------------------------------------------ #
    @abstractmethod
    def complete(self, system: str, user: str, *, max_tokens: int = 2048) -> LLMResult:
        """Return a completion for the given prompts."""
        raise NotImplementedError

    # -- helpers ------------------------------------------------------------- #
    @property
    def is_mock(self) -> bool:
        return self.name == "mock"

    def describe(self) -> str:
        """Human-readable label (never includes the API key)."""
        return f"{self.name}:{self.model or 'default'}"
