from __future__ import annotations

import hmac
import logging

from fastapi import Depends, Request
from fastapi.security import APIKeyHeader

from ..auth import TokenError, profile_from_claims, verify_access_token
from ..config import Settings, get_settings
from ..github_integration import GitHubClient
from ..llm import build_provider
from ..llm.base import ProviderUnavailableError
from ..logguard.api.errors import api_error
from ..services import AnalysisService
from ..services.user_credentials import (
    USER_KEY_PROVIDERS,
    CredentialStorageError,
    get_stored_credential,
)
from ..storage import ReportStore, get_db

logger = logging.getLogger(__name__)

#: Header name for the internal service key (LogGuard write endpoints only).
#: This is NOT a customer login mechanism.
_AUTH_HEADER = APIKeyHeader(name="X-API-KEY", auto_error=False)


def get_configuration() -> Settings:
    return get_settings()


def get_github_client() -> GitHubClient:
    return GitHubClient(settings=get_configuration())


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization") or request.headers.get("Authorization")
    if not header:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def current_user(request: Request) -> dict | None:
    """Resolve the Supabase user from a verified access token, or ``None``."""
    token = _bearer_token(request)
    if token is None:
        return None
    try:
        claims = verify_access_token(token)
        profile = profile_from_claims(claims)
    except TokenError as exc:
        logger.debug("Rejected access token: %s", exc)
        return None

    db = get_db()
    existing = db.get_profile(profile["id"])
    if (
        existing is None
        or existing.get("email") != profile["email"]
        or (profile.get("name") and existing.get("name") != profile["name"])
    ):
        existing = db.upsert_profile(
            user_id=profile["id"],
            email=profile["email"],
            name=profile.get("name"),
        )
    return {
        "id": existing["id"],
        "email": existing["email"],
        "name": existing.get("name") or profile["name"],
    }


def require_user(request: Request) -> dict:
    """FastAPI dependency: a verified Supabase access token is mandatory."""
    user = current_user(request)
    if user is None:
        raise api_error(401, "Not authenticated")
    return user


def get_analysis_service(user: dict = Depends(require_user)) -> AnalysisService:
    settings = get_configuration()
    db = get_db()
    stored_provider = db.get_user_setting(user["id"], "ai_provider")
    provider_name = (stored_provider or settings.effective_provider()).lower()
    if provider_name not in {"gemini", "groq", "adaption", "mock"}:
        provider_name = settings.effective_provider().lower()

    def _build_provider():
        key = None
        if provider_name in USER_KEY_PROVIDERS:
            try:
                key = get_stored_credential(db, settings, user["id"], provider_name)
            except CredentialStorageError as exc:
                raise ProviderUnavailableError(str(exc)) from exc
        return build_provider(settings, name=provider_name, api_key=key)

    return AnalysisService(
        settings=settings,
        user_id=user["id"],
        provider_factory=_build_provider,
    )


def get_report_store() -> ReportStore:
    return ReportStore()


def require_auth(
    api_key: str | None = Depends(_AUTH_HEADER),
    settings: Settings = Depends(get_configuration),
) -> str:
    """Internal shared-key check for service-to-service calls only.

    No customer route uses this dependency. Supabase access tokens are the
    only customer identity; ``GITSHIELD_API_AUTH_KEY`` is not a login.
    """
    expected = settings.api_auth_key
    if not expected:
        return ""
    if api_key is None:
        raise api_error(401, "Missing X-API-KEY header")
    if not hmac.compare_digest(api_key, expected):
        raise api_error(403, "Invalid API key")
    return api_key
