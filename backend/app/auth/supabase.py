"""Verify Supabase access tokens.

Supabase Auth is the only password/session system. This module checks the
browser's ``Authorization: Bearer <access_token>`` header:

- asymmetric project keys are verified with the project JWKS (cached);
- the legacy HS256 project secret is accepted when ``SUPABASE_JWT_SECRET`` is set;
- ``exp``, ``aud``, ``iss`` and ``sub`` are enforced.

No token, password or secret is ever logged or returned.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt

from ..config import Settings, get_settings

logger = logging.getLogger(__name__)


class TokenError(Exception):
    """The access token is missing, malformed, expired or not verifiable."""


@dataclass
class _JwksCache:
    keys: dict[str, Any]
    expires_at: float


_jwks_cache: dict[str, _JwksCache] = {}
_jwks_lock = threading.Lock()


def _normalize_name(claims: dict[str, Any]) -> str | None:
    meta = claims.get("user_metadata") or {}
    if not isinstance(meta, dict):
        return None
    for key in ("name", "full_name", "display_name"):
        value = meta.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:80]
    return None


def profile_from_claims(claims: dict[str, Any]) -> dict[str, Any]:
    """Map verified Supabase claims to the GitShield profile shape."""
    email = claims.get("email")
    if not isinstance(email, str) or not email.strip():
        raise TokenError("The access token has no email claim")
    user_id = claims.get("sub")
    if not isinstance(user_id, str) or not user_id.strip():
        raise TokenError("The access token has no subject")
    return {
        "id": user_id.strip(),
        "email": email.strip().lower(),
        "name": _normalize_name(claims) or email.split("@")[0][:80],
    }


def _fetch_jwks(url: str, settings: Settings) -> dict[str, Any]:
    now = time.monotonic()
    with _jwks_lock:
        cached = _jwks_cache.get(url)
        if cached and cached.expires_at > now:
            return cached.keys

    response = httpx.get(url, timeout=5.0)
    response.raise_for_status()
    payload = response.json()
    raw_keys = payload.get("keys")
    if not isinstance(raw_keys, list):
        raise TokenError("The Supabase JWKS response is invalid")

    keys: dict[str, Any] = {}
    for raw in raw_keys:
        if not isinstance(raw, dict) or not raw.get("kid"):
            continue
        try:
            keys[raw["kid"]] = jwt.PyJWK(raw).key
        except Exception:  # noqa: BLE001 - skip unsupported key types
            logger.warning("Skipping unsupported JWKS key type=%s", raw.get("kty"))
    if not keys:
        raise TokenError("The Supabase project has no usable signing keys")

    ttl = max(30, settings.supabase_jwks_cache_seconds)
    with _jwks_lock:
        _jwks_cache[url] = _JwksCache(keys=keys, expires_at=now + ttl)
    return keys


def clear_jwks_cache() -> None:
    """Drop the cached keys (used by tests after changing the project)."""
    with _jwks_lock:
        _jwks_cache.clear()


def verify_access_token(
    token: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Return verified claims, or raise :class:`TokenError`."""
    settings = settings or get_settings()
    if not token or not token.strip():
        raise TokenError("Missing access token")

    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise TokenError("Malformed access token") from exc

    alg = header.get("alg")
    if not isinstance(alg, str):
        raise TokenError("The access token has no algorithm")

    issuer = settings.supabase_issuer()
    key: Any
    algorithms: list[str]

    if alg == "HS256":
        if not settings.supabase_jwt_secret:
            raise TokenError("HS256 tokens are not accepted: no Supabase JWT secret")
        key = settings.supabase_jwt_secret
        algorithms = ["HS256"]
    else:
        jwks_url = settings.supabase_jwks_url()
        if not jwks_url:
            raise TokenError("Supabase is not configured on the backend")
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise TokenError("The access token has no key id")
        keys = _fetch_jwks(jwks_url, settings)
        if kid not in keys:
            # Keys rotate: fetch once more before rejecting.
            with _jwks_lock:
                _jwks_cache.pop(jwks_url, None)
            keys = _fetch_jwks(jwks_url, settings)
        if kid not in keys:
            raise TokenError("Unknown access token key")
        key = keys[kid]
        algorithms = [alg]

    options = {"require": ["exp", "sub", "aud"]}
    try:
        claims = jwt.decode(
            token,
            key=key,
            algorithms=algorithms,
            audience=settings.supabase_jwt_audience,
            issuer=issuer,
            options=options,
        )
    except jwt.PyJWTError as exc:
        raise TokenError("Invalid or expired access token") from exc

    role = claims.get("role")
    if role is not None and role != "authenticated":
        raise TokenError("The access token is not a user token")
    return claims
