"""Groq provider.

Groq exposes an OpenAI-compatible ``/chat/completions`` endpoint. We hit it
directly with :mod:`httpx` so no OpenAI SDK is required.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from ..utils.logging import register_secret
from .base import LLMError, LLMProvider, LLMResult

logger = logging.getLogger(__name__)


class GroqProvider(LLMProvider):
    """Talks to Groq's OpenAI-compatible chat-completions endpoint."""

    name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str = "llama-3.3-70b-versatile",
        base_url: str = "https://api.groq.com/openai/v1",
        timeout: float = 90.0,
    ) -> None:
        super().__init__(model)
        register_secret(api_key)
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout
        self._http = httpx.Client(timeout=timeout)

    def close(self) -> None:
        self._http.close()

    def complete(self, system: str, user: str, *, max_tokens: int = 2048) -> LLMResult:
        url = f"{self.base_url}/chat/completions"
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_completion_tokens": max_tokens,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        try:
            resp = self._http.post(url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise LLMError(f"groq request failed: {exc}") from exc

        if resp.status_code >= 400:
            raise LLMError(f"groq API error {resp.status_code}: {resp.text[:300]}")

        try:
            payload = resp.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise LLMError(f"groq returned malformed JSON: {exc}") from exc
        try:
            choice = payload["choices"][0]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"groq response missing choices: {exc}") from exc
        text = ((choice.get("message") or {}).get("content")) or ""
        if not text.strip():
            raise LLMError("groq returned an empty response")
        usage = payload.get("usage") or {}
        return LLMResult(
            text=text,
            provider=self.name,
            model=self.model,
            usage=usage if isinstance(usage, dict) else {},
            raw=payload,
        )
