"""Helpers for signing Supabase-style access tokens in tests."""

from __future__ import annotations

import time
from typing import Any

import jwt

SECRET = "test-supabase-jwt-secret"
AUDIENCE = "authenticated"


def make_token(
    *,
    sub: str,
    email: str,
    name: str = "Test User",
    secret: str = SECRET,
    audience: str = AUDIENCE,
    role: str = "authenticated",
    expires_in: int = 3600,
    issuer: str | None = None,
    extra: dict[str, Any] | None = None,
) -> str:
    now = int(time.time())
    payload: dict[str, Any] = {
        "sub": sub,
        "email": email,
        "role": role,
        "aud": audience,
        "iat": now,
        "exp": now + expires_in,
        "user_metadata": {"name": name},
    }
    if issuer:
        payload["iss"] = issuer
    if extra:
        payload.update(extra)
    return jwt.encode(payload, secret, algorithm="HS256")


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
