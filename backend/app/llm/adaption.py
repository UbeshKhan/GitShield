"""Adaption provider.

Adaption (Adaption Labs) exposes a Responses-style inference API at
``/api/v1/responses``. We hit it directly with :mod:`httpx`.

The request body uses ``instructions`` (system prompt), ``input`` (user
prompt) and ``model``. The response object contains ``output_text``
(concatenated completion) or a list of ``output`` parts where each part
with ``type == "output_text"`` has a ``text`` field.

Docs: https://github.com/adaptionlabs/adaption-api-docs
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from ..utils.logging import register_secret
from .base import LLMError, LLMProvider, LLMResult, ProviderUnavailableError

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.prod.adaptionlabs.ai"
DEFAULT_MODEL = "deepseek-v4-flash"


class AdaptionProvider(LLMProvider):
    """Talks to Adaption's Responses inference endpoint."""

    name = "adaption"

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE_URL,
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
        url = f"{self.base_url}/api/v1/responses"
        body: dict[str, Any] = {
            "model": self.model,
            "instructions": system,
            "input": user,
            "stream": False,
        }
        # ``max_tokens`` is intentionally not sent as ``max_output_tokens``:
        # the hosted reasoning models spend the whole budget on reasoning and
        # then return no ``output_text``. Let the API apply its own limit.
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            resp = self._http.post(url, json=body, headers=headers)
        except httpx.ConnectError as exc:
            raise ProviderUnavailableError(
                f"Cannot reach Adaption at {self.base_url}: {exc}"
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"adaption request failed: {exc}") from exc

        if resp.status_code in (401, 403):
            raise ProviderUnavailableError(
                f"Adaption rejected the credentials (HTTP {resp.status_code}). "
                "Check GITSHIELD_ADAPTION_API_KEY on the backend."
            )
        if resp.status_code == 429:
            raise LLMError("adaption API rate limit exceeded (429)" f" body={resp.text[:200]!r}")
        if resp.status_code >= 400:
            raise LLMError(f"adaption API error {resp.status_code}: {resp.text[:300]}")

        try:
            payload = resp.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise LLMError(f"adaption returned malformed JSON: {exc}") from exc

        text = self._extract_text(payload)
        if not text.strip():
            # Adaption can return HTTP 200 with an ``error`` object instead of
            # output. Surface that message rather than a generic empty error.
            err = payload.get("error")
            if isinstance(err, dict) and err.get("message"):
                raise LLMError(f"adaption API error: {err['message']}")
            raise LLMError("adaption returned an empty response")

        usage = payload.get("usage") or {}
        return LLMResult(
            text=text,
            provider=self.name,
            model=self.model,
            usage=usage if isinstance(usage, dict) else {},
            raw=payload,
        )

    @staticmethod
    def _extract_text(payload: dict[str, Any]) -> str:
        """Extract completion text from an Adaption response.

        Preferred: the top-level ``output_text`` field (concatenated text of
        all output parts).  Fallback: iterate ``output[]`` items and, for
        each item that is a message object (``type == "message"``), look at
        its ``content[]`` array for blocks where ``type == "output_text"``.
        Also handles the case where ``output[]`` items are directly
        ``type == "output_text"`` blocks (flat structure).
        Raises ``LLMError`` if a refusal is found and no text is available.
        """
        # Preferred: top-level output_text (convenience property that
        # concatenates all output_text content blocks)
        output_text = payload.get("output_text")
        if isinstance(output_text, str) and output_text.strip():
            return output_text

        # Fallback: iterate output items
        # The documented schema nests text inside:
        #   output[].content[].text  where content[].type == "output_text"
        # Some responses may have flat output items with type == "output_text"
        parts = payload.get("output") or []
        texts: list[str] = []
        has_refusal = False

        for part in parts:
            ptype = part.get("type")
            # Nested structure: message object with content[] blocks
            if ptype == "message":
                for block in part.get("content") or []:
                    btype = block.get("type")
                    if btype == "output_text":
                        t = block.get("text")
                        if isinstance(t, str) and t.strip():
                            texts.append(t)
                    elif btype == "refusal":
                        has_refusal = True
            # Flat structure: direct output_text or refusal part
            elif ptype == "output_text":
                t = part.get("text")
                if isinstance(t, str) and t.strip():
                    texts.append(t)
            elif ptype == "refusal":
                has_refusal = True

        # Also check top-level refusal field
        top_refusal = payload.get("refusal")
        if isinstance(top_refusal, str) and top_refusal.strip():
            has_refusal = True

        if texts:
            return "\n".join(texts)

        if has_refusal:
            raise LLMError("adaption response contained a refusal with no usable text")

        # Last resort: try response_text key
        resp_text = payload.get("response_text")
        if isinstance(resp_text, str) and resp_text.strip():
            return resp_text

        return ""
