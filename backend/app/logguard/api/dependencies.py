"""API dependencies (Person 3): auth, rate limiting, DB sessions.

Auth freeze (matrix A14): GET endpoints are public; POST endpoints require
`X-API-KEY: <UUIDv4>` matching `API_AUTH_KEY`. Missing key -> 401,
present-but-invalid key -> 403. No HMAC in the MVP.

Rate limits (matrix §4.1): POST 60 req/min/IP, GET 120 req/min/IP; exceeded
-> 429 with a `Retry-After` header. Implemented as a small in-memory fixed
window keyed by (client IP, method group); `reset()` and `try_check()` exist
for tests. The AI explainer uses its own limiter (`ai_rate_limiter`, 5
prompts/min, blueprint §5 / matrix §4.2 row 8, A22) which is independent of
the edge limits but shares the same per-IP accounting.
"""
from __future__ import annotations

import math
import time
from collections import defaultdict
from collections.abc import Iterator

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session, sessionmaker

from app.logguard.api.errors import api_error
from app.logguard.config import get_settings

POST_LIMIT_PER_MIN = 60
GET_LIMIT_PER_MIN = 120
# AI explainer limit (blueprint §5): 5 prompts/min, applied at the explainer.
AI_PROMPTS_PER_MIN = 5
_AI_WINDOW_SECONDS = 60.0


class RateLimiter:
    """Fixed-window per-IP limiter (window = 60s)."""

    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], list[float]] = defaultdict(list)

    def reset(self) -> None:
        self._hits.clear()

    def try_check(self, client_ip: str, group: str, limit: int) -> bool:
        """Return True and record the hit when within the limit, else False.

        Prunes expired timestamps so the in-memory window stays bounded.
        """
        now = time.monotonic()
        key = (client_ip, group)
        window = [t for t in self._hits[key] if now - t < _AI_WINDOW_SECONDS]
        self._hits[key] = window
        if len(window) >= limit:
            return False
        window.append(now)
        self._hits[key] = window
        return True

    def seconds_until_allowed(self, client_ip: str, group: str) -> int:
        """Seconds to wait before the next hit is admitted (min 1)."""
        now = time.monotonic()
        window = [t for t in self._hits.get((client_ip, group), []) if now - t < _AI_WINDOW_SECONDS]
        if not window:
            return 1
        wait = _AI_WINDOW_SECONDS - (now - window[0])
        return max(1, math.ceil(wait))

    def check(self, client_ip: str, group: str, limit: int) -> None:
        """Record a hit or raise a 429 carrying a `Retry-After` header."""
        if not self.try_check(client_ip, group, limit):
            retry_after = self.seconds_until_allowed(client_ip, group)
            raise api_error(
                429,
                "Rate limit exceeded. Try again later.",
                headers={"Retry-After": str(retry_after)},
            )


rate_limiter = RateLimiter()
# Separate limiter for the AI explainer (5 prompts/min); independent of the
# POST/GET edge limits so a provider burst never 429s unrelated requests.
ai_rate_limiter = RateLimiter()


def get_db(request: Request) -> Iterator[Session]:
    """Yield a DB session.

    Uses ``app.state.session_factory`` when the host app wired one (GitShield
    integration or standalone LogGuard app); otherwise falls back to the
    module-level default factory built from settings. This keeps the frozen
    routers working in both embeddings without changes to their code.
    """
    factory = getattr(request.app.state, "session_factory", None)
    if factory is None:
        from app.logguard.storage.database import get_default_session_factory

        factory = get_default_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """POST auth dependency: 401 missing / 403 invalid (matrix A14)."""
    if x_api_key is None or x_api_key == "":
        raise api_error(401, "Missing X-API-KEY header")
    configured = get_settings().api_auth_key
    if not configured or x_api_key != configured:
        raise api_error(403, "Invalid API key")


def viewer_owner(request: Request) -> str | None:
    """Return the Supabase user id for the request, or ``None``.

    A missing Authorization header means an internal/API-key client: it sees
    system-owned (legacy, owner NULL) data only. A header that is present but
    invalid is rejected with 401.
    """
    header = request.headers.get("authorization") or request.headers.get("Authorization")
    if not header:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise api_error(401, "Not authenticated")
    from app.auth import TokenError, profile_from_claims, verify_access_token

    try:
        return profile_from_claims(verify_access_token(token.strip()))["id"]
    except TokenError as exc:
        raise api_error(401, "Not authenticated") from exc


def rate_limit(request: Request) -> None:
    """Rate-limit dependency applied per router group (GET vs POST)."""
    client_ip = request.client.host if request.client else "unknown"
    if request.method == "POST":
        rate_limiter.check(client_ip, "POST", POST_LIMIT_PER_MIN)
    else:
        rate_limiter.check(client_ip, "GET", GET_LIMIT_PER_MIN)


def get_rate_limit_dependency():
    return Depends(rate_limit)
