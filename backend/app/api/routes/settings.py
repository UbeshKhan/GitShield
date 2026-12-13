"""Per-user runtime settings endpoint.

Each signed-in user selects their own AI provider. The selection is stored in
``user_settings`` and survives restarts. API keys stay in backend environment
variables; only configured/not-configured flags are returned.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel, field_validator

from ...config import get_settings
from ...storage import get_db
from ..dependencies import require_user

logger = logging.getLogger(__name__)

router = APIRouter()

_VALID_PROVIDERS = {"gemini", "groq", "adaption"}


def _effective_for(provider: str, settings) -> str:
    """Mirror of Settings.effective_provider() but for an arbitrary provider name."""
    if provider == "mock":
        return "mock"
    if provider == "adaption":
        # Never report a mock fallback for Adaption; the UI shows a clear error.
        return "adaption"
    if not settings.api_key_for(provider):
        return "mock"
    return provider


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
        if v not in _VALID_PROVIDERS:
            raise ValueError(f"ai_provider must be one of {sorted(_VALID_PROVIDERS)}")
        return v


def _response(provider: str, settings) -> SettingsResponse:
    return SettingsResponse(
        ai_provider=provider,
        ai_model=settings.resolved_model(provider),
        gemini_configured=bool(settings.gemini_api_key),
        groq_configured=bool(settings.groq_api_key),
        adaption_configured=bool(settings.adaption_api_key),
        effective_provider=_effective_for(provider, settings),
    )


@router.get("/settings", response_model=SettingsResponse, tags=["settings"])
def get_settings_endpoint(user: dict = Depends(require_user)) -> SettingsResponse:
    """Return the current user's provider configuration (no secrets)."""
    settings = get_settings()
    stored = get_db().get_user_setting(user["id"], "ai_provider")
    provider = stored or settings.ai_provider
    return _response(provider, settings)


@router.put("/settings", response_model=SettingsResponse, tags=["settings"])
def update_settings_endpoint(
    body: SettingsUpdate,
    user: dict = Depends(require_user),
) -> SettingsResponse:
    """Persist this user's AI provider selection."""
    settings = get_settings()
    provider = body.ai_provider
    logger.info("Provider selection changed for user %s", user["id"])
    get_db().set_user_setting(user["id"], "ai_provider", provider)
    return _response(provider, settings)
