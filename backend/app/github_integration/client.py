"""Low-level GitHub REST API client.

A thin, dependency-light wrapper over :mod:`httpx`. It handles:

* Bearer/Basic authentication with a Personal Access Token.
* Rate-limit awareness (honours ``Retry-After`` on 403/429).
* Token sanitisation: the token is stored on the client and never included
  in exceptions, logs, or returned payloads.

The client performs only read-only GETs. It never opens a write connection
and never pushes.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from ..config import Settings, get_settings
from ..utils.logging import register_secret

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = {403, 429}
DEFAULT_MAX_RETRIES = 3


class GitHubAPIError(Exception):
    """Base error for GitHub API problems."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class RateLimitExceeded(GitHubAPIError):
    """Raised when GitHub rate limits block further requests."""


class GitHubClient:
    """A minimal, token-authenticated GitHub REST client."""

    def __init__(
        self,
        token: str | None = None,
        base_url: str | None = None,
        settings: Settings | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self.base_url = (base_url or self._settings.github_api_base).rstrip("/")
        self.token = token if token is not None else self._settings.github_token
        self.timeout = timeout if timeout is not None else self._settings.github_timeout
        self.max_retries = (
            max_retries if max_retries is not None else self._settings.github_max_retries
        )
        # Register the token so it is always redacted from logs.
        register_secret(self.token)
        self._http = httpx.Client(base_url=self.base_url, timeout=self.timeout)

    # -- lifecycle ----------------------------------------------------------- #
    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> GitHubClient:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # -- internals ----------------------------------------------------------- #
    def _headers(self, accept: str = "application/vnd.github+json") -> dict[str, str]:
        headers = {
            "Accept": accept,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "GitShield/0.1",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        accept: str = "application/vnd.github+json",
    ) -> httpx.Response:
        url = path if path.startswith("http") else path.lstrip("/")
        max_retries = self.max_retries
        last_response: httpx.Response | None = None
        for attempt in range(1, max_retries + 1):
            try:
                resp = self._http.request(
                    method,
                    url,
                    params=params,
                    json=json_body,
                    headers=self._headers(accept),
                )
            except httpx.TimeoutException:
                if attempt < max_retries:
                    backoff = 2.0**attempt
                    logger.warning(
                        "GitHub %s %s timed out (attempt %d/%d); retrying in %.1fs",
                        method,
                        path,
                        attempt,
                        max_retries,
                        backoff,
                    )
                    time.sleep(backoff)
                    continue
                raise GitHubAPIError(
                    f"GitHub API request timed out after {max_retries} attempts",
                    status=None,
                ) from None
            except httpx.ConnectError as exc:
                if attempt < max_retries:
                    backoff = 2.0**attempt
                    logger.warning(
                        "GitHub %s %s connection error (attempt %d/%d); retrying in %.1fs",
                        method,
                        path,
                        attempt,
                        max_retries,
                        backoff,
                    )
                    time.sleep(backoff)
                    continue
                raise GitHubAPIError(
                    f"GitHub API connection failed: {exc.__class__.__name__}",
                    status=None,
                ) from exc
            last_response = resp
            if resp.status_code in RETRYABLE_STATUS:
                retry_after = float(resp.headers.get("Retry-After", "1") or 1)
                if attempt < max_retries:
                    logger.warning(
                        "GitHub %s %s -> %s (rate-limited); sleeping %.1fs",
                        method,
                        path,
                        resp.status_code,
                        retry_after,
                    )
                    time.sleep(min(retry_after, 10))
                    continue
                if resp.status_code == 429:
                    raise RateLimitExceeded(
                        "GitHub API rate limit exceeded", status=resp.status_code
                    )
                # 403 that is not rate-limit -> fall through to error handling.
            if resp.status_code >= 400:
                self._raise_for_status(method, path, resp)
            return resp
        # Should not reach here; kept for safety.
        assert last_response is not None
        self._raise_for_status(method, path, last_response)
        return last_response

    def _raise_for_status(self, method: str, path: str, resp: httpx.Response) -> None:
        # Never include response bodies or the token in the message.
        detail = ""
        try:
            body = resp.json()
            if isinstance(body, dict) and body.get("message"):
                detail = str(body.get("message"))[:200]
        except Exception:  # noqa: BLE001
            detail = resp.text[:200]
        raise GitHubAPIError(
            f"GitHub {method} {path} failed with HTTP {resp.status_code}"
            + (f" ({detail})" if detail else ""),
            status=resp.status_code,
        )

    # -- public read-only endpoints ----------------------------------------- #
    def get(self, path: str, **kwargs: Any) -> Any:
        return self._request("GET", path, **kwargs).json()

    def get_repo(self, owner: str, name: str) -> dict[str, Any]:
        return self.get(f"/repos/{owner}/{name}")

    def get_branches(self, owner: str, name: str, per_page: int = 100) -> list[dict[str, Any]]:
        return self.get(f"/repos/{owner}/{name}/branches", params={"per_page": per_page})

    def get_tree(self, owner: str, name: str, ref: str, recursive: bool = True) -> dict[str, Any]:
        params: dict[str, Any] = {"recursive": int(recursive)}
        return self.get(f"/repos/{owner}/{name}/git/trees/{ref}", params=params)

    def get_file(self, owner: str, name: str, path: str, ref: str) -> dict[str, Any]:
        return self.get(
            f"/repos/{owner}/{name}/contents/{path}",
            params={"ref": ref},
            accept="application/vnd.github+json",
        )

    def get_raw(self, owner: str, name: str, path: str, ref: str) -> bytes:
        """Fetch raw file contents (used to decode base64 content payloads)."""
        return self._request(
            "GET", f"/repos/{owner}/{name}/contents/{path}", params={"ref": ref}
        ).json()

    def get_rate_limit(self) -> dict[str, Any]:
        return self.get("/rate_limit")

    def authenticated(self) -> bool:
        """Return whether a token is configured."""
        return bool(self.token)
