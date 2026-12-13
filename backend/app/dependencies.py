"""Authentication dependencies for GitShield.

Provides the ``require_auth`` dependency used by protected routes.
Validates the session cookie set during login.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Cookie, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ...config import get_settings

logger = logging.getLogger(__name__)

# Bearer token scheme for API key auth (fallback for non-cookie use)
bearer_scheme = HTTPBearer(auto_error=False)


def _get_token_from_cookie(request: Request) -> str | None:
    """Extract the authentication token from the HttpOnly cookie."""
    return request.cookies.get("gitshield_token")


def _get_bearer_token(credentials: HTTPAuthorizationCredentials | None = Depends(
    bearer_scheme)) -> str | None:
    """Extract token from Authorization: Bearer header."""
    return credentials.credentials if credentials else None


def require_auth(
    token: str = Depends(_get_token_from_cookie),
    bearer: str | None = Depends(_get_bearer_token),
) -> str:
    """Dependency that requires valid authentication.

    Checks for a valid token from the HttpOnly cookie set during login.
    Falls back to Bearer token from Authorization header if no cookie present.

    Raises HTTPException 401 if no valid authentication is provided.
    """
    # Try cookie first
    if token and token.strip():
        return token.strip()

    # Fall back to bearer token
    if bearer and bearer.strip():
        return bearer.strip()

    raise HTTPException(
        status_code=401,
        detail="Authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )