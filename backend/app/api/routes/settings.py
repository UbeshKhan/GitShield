"""Per-user AI provider settings and credentials.

Each signed-in user selects their own provider. Adaption is the default and
uses the project's backend-only key. Gemini and Groq keys are supplied by the
user, encrypted at rest, and scoped to that user's account. No endpoint ever
returns a stored key.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from ...config import get_settings
from ...llm import build_provider
from ...llm.base import LLMError, ProviderUnavailableError
from ...services.user_credentials import (
    CredentialStorageError,
    get_stored_credential,
    save_user_credential,
    user_has_credential,
)
from ...storage import get_db
from ..dependencies import require_user

logger = logging.getLogger(__name__)

router = APIRouter()

_USER_SELECTABLE = {"adaption", "gemini", "groq"}
_USER_KEY_PROVIDERS = {"gemini", "groq"}


class SettingsResponse(BaseModel):
    ai_provider: str
    ai_model: str
    gemini_configured: bool
    groq_configured: bool
    adaption_configured: bool
    effective_provider: str


class SettingsUpdate(BaseModel):
    ai_provider: str

    @field_validator("ai_provider")
    @classmethod
    def validate_provider(cls, v: str) -> str:
        v = v.lower().strip()
        if v not in _USER_SELECTABLE:
            raise ValueError(f"ai_provider must be one of {sorted(_USER_SELECTABLE)}")
        return v


class CredentialUpdate(BaseModel):
    provider: str
    api_key: str = Field(min_length=8, max_length=4096)

    @field_validator("provider")
    @classmethod
    def validate_provider(cls, v: str) -> str:
        v = v.lower().strip()
        if v not in _USER_KEY_PROVIDERS:
            raise ValueError(
                "Only gemini and groq keys can be supplied by users; "
                "the Adaption key is managed by the backend"
            )
        return v

    @field_validator("api_key")
    @classmethod
    def strip_key(cls, v: str) -> str:
        value = v.strip()
        if not value:
            raise ValueError("api_key must not be blank")
        return value


class ConnectionTestRequest(BaseModel):
    ai_provider: str
    #: Optional draft key from the form; used for this request only and
    #: never persisted by the test endpoint.
    api_key: str | None = Field(default=None, max_length=4096)

    @field_validator("ai_provider")
    @classmethod
    def validate_provider(cls, v: str) -> str:
        v = v.lower().strip()
        if v not in _USER_SELECTABLE:
            raise ValueError(f"ai_provider must be one of {sorted(_USER_SELECTABLE)}")
        return v

    @field_validator("api_key")
    @classmethod
    def strip_optional_key(cls, v: str | None) -> str | None:
        if v is None:
            return None
        value = v.strip()
        return value or None


class ConnectionTestResponse(BaseModel):
    ok: bool
    provider: str
    model: str
    message: str


def _configured_for(user_id: str, provider: str, settings, db) -> bool:
    if provider == "adaption":
        return bool(settings.adaption_api_key)
    return user_has_credential(db, user_id, provider) or bool(settings.api_key_for(provider))


def _response(user_id: str, provider: str, settings, db) -> SettingsResponse:
    return SettingsResponse(
        ai_provider=provider,
        ai_model=settings.resolved_model(provider),
        gemini_configured=_configured_for(user_id, "gemini", settings, db),
        groq_configured=_configured_for(user_id, "groq", settings, db),
        adaption_configured=_configured_for(user_id, "adaption", settings, db),
        # Never report a mock fallback: a missing credential is an error the
        # UI and scan responses surface explicitly.
        effective_provider=provider,
    )


@router.get("/settings", response_model=SettingsResponse, tags=["settings"])
def get_settings_endpoint(user: dict = Depends(require_user)) -> SettingsResponse:
    """Return the current user's provider configuration (no secrets)."""
    settings = get_settings()
    db = get_db()
    stored = db.get_user_setting(user["id"], "ai_provider")
    provider = stored or settings.ai_provider
    return _response(user["id"], provider, settings, db)


@router.put("/settings", response_model=SettingsResponse, tags=["settings"])
def update_settings_endpoint(
    body: SettingsUpdate,
    user: dict = Depends(require_user),
) -> SettingsResponse:
    """Persist this user's AI provider selection."""
    settings = get_settings()
    logger.info("Provider selection changed for user %s", user["id"])
    get_db().set_user_setting(user["id"], "ai_provider", body.ai_provider)
    return _response(user["id"], body.ai_provider, settings, get_db())


@router.put("/settings/credentials", response_model=SettingsResponse, tags=["settings"])
def update_credentials_endpoint(
    body: CredentialUpdate,
    user: dict = Depends(require_user),
) -> SettingsResponse:
    """Encrypt and save a Gemini or Groq key for the authenticated user."""
    settings = get_settings()
    db = get_db()
    try:
        save_user_credential(db, settings, user["id"], body.provider, body.api_key)
    except CredentialStorageError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    logger.info("Saved %s credential for user %s", body.provider, user["id"])
    stored_provider = db.get_user_setting(user["id"], "ai_provider") or settings.ai_provider
    return _response(user["id"], stored_provider, settings, db)


@router.delete(
    "/settings/credentials/{provider}",
    response_model=SettingsResponse,
    tags=["settings"],
)
def delete_credentials_endpoint(
    provider: str,
    user: dict = Depends(require_user),
) -> SettingsResponse:
    """Remove the authenticated user's saved key for Gemini or Groq."""
    normalized = provider.lower().strip()
    if normalized not in _USER_KEY_PROVIDERS:
        raise HTTPException(
            status_code=422,
            detail=(
                "Only gemini and groq credentials can be removed; "
                "the Adaption key is managed by the backend"
            ),
        )

    settings = get_settings()
    db = get_db()
    db.delete_user_credential(user["id"], normalized)
    logger.info("Removed %s credential for user %s", normalized, user["id"])
    stored_provider = db.get_user_setting(user["id"], "ai_provider") or settings.ai_provider
    return _response(user["id"], stored_provider, settings, db)


@router.post(
    "/settings/test",
    response_model=ConnectionTestResponse,
    tags=["settings"],
)
def test_connection_endpoint(
    body: ConnectionTestRequest,
    user: dict = Depends(require_user),
) -> ConnectionTestResponse:
    """Make a minimal live call to the selected provider.

    A draft key from the form (if any) is used in memory only. Stored keys are
    decrypted server-side and never included in the response.
    """
    settings = get_settings()
    db = get_db()

    key: str | None = None
    if body.ai_provider in _USER_KEY_PROVIDERS:
        if body.api_key:
            key = body.api_key
        else:
            try:
                key = get_stored_credential(db, settings, user["id"], body.ai_provider)
            except CredentialStorageError as exc:
                return ConnectionTestResponse(
                    ok=False,
                    provider=body.ai_provider,
                    model=settings.resolved_model(body.ai_provider),
                    message=str(exc),
                )

    try:
        provider = build_provider(settings, name=body.ai_provider, api_key=key)
    except ProviderUnavailableError as exc:
        return ConnectionTestResponse(
            ok=False,
            provider=body.ai_provider,
            model=settings.resolved_model(body.ai_provider),
            message=str(exc),
        )

    try:
        provider.complete(
            "You are a connectivity check. Reply with the single word OK.",
            "Reply with OK.",
            max_tokens=16,
        )
    except ProviderUnavailableError as exc:
        return ConnectionTestResponse(
            ok=False,
            provider=body.ai_provider,
            model=provider.model,
            message=str(exc),
        )
    except LLMError as exc:
        return ConnectionTestResponse(
            ok=False,
            provider=body.ai_provider,
            model=provider.model,
            message=str(exc),
        )
    except Exception:  # noqa: BLE001 - report a generic failure, log details
        logger.exception("Provider connection test failed for %s", body.ai_provider)
        return ConnectionTestResponse(
            ok=False,
            provider=body.ai_provider,
            model=provider.model,
            message="The provider connection test failed. Check the backend logs.",
        )
    finally:
        close = getattr(provider, "close", None)
        if callable(close):
            close()

    return ConnectionTestResponse(
        ok=True,
        provider=body.ai_provider,
        model=provider.model,
        message="Connection successful.",
    )
