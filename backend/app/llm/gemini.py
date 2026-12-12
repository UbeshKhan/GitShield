"""Google Gemini provider.

Uses the Generative Language REST API via :mod:`httpx` — no SDK required,
which keeps the dependency footprint small. The API key is passed through
the ``x-goog-api-key`` header and is never logged.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from ..utils.logging import register_secret
from .base import LLMError, LLMProvider, LLMResult

logger = logging.getLogger(__name__)


class GeminiProvider(LLMProvider):
    """Talks to Gemini through its public REST endpoint."""

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.0-flash",
        base_url: str = "https://generativelanguage.googleapis.com",
        timeout: float = 60.0,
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
        url = f"{self.base_url}/v1beta/models/{self.model}:generateContent"
        body: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "system_instruction": {"parts": [{"text": system}]},
            "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.2},
        }
        headers = {"Content-Type": "application/json", "x-goog-api-key": self._api_key}
        try:
            resp = self._http.post(url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise LLMError(f"gemini request failed: {exc}") from exc

        if resp.status_code >= 400:
            raise LLMError(f"gemini API error {resp.status_code}: {resp.text[:300]}")

        try:
            payload = resp.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise LLMError(f"gemini returned malformed JSON: {exc}") from exc
        text = _extract_text(payload)
        if not text:
            raise LLMError("gemini returned an empty response")
        usage = payload.get("usageMetadata") or {}
        return LLMResult(
            text=text,
            provider=self.name,
            model=self.model,
            usage=usage if isinstance(usage, dict) else {},
            raw=payload,
        )


def _extract_text(payload: dict[str, Any]) -> str:
    """Pull the candidate text out of a generateContent payload."""
    parts: list[str] = []
    for cand in payload.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            if isinstance(part, dict) and "text" in part:
                parts.append(str(part["text"]))
    return "\n".join(parts).strip()
