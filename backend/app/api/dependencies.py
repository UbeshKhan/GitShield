from __future__ import annotations

import hmac
import logging

from fastapi import Depends
from fastapi.security import APIKeyHeader

from ..config import Settings, get_settings
from ..github_integration import GitHubClient
from ..logguard.api.errors import api_error
from ..services import AnalysisService
from ..storage import ReportStore

logger = logging.getLogger(__name__)

#: Header name for the API key.
#: Standardized on ``X-API-KEY`` to match the frozen LogGuard contract
#: (matrix A14) used across the consolidated product.
_AUTH_HEADER = APIKeyHeader(name="X-API-KEY", auto_error=False)


def get_configuration() -> Settings:
    return get_settings()


def get_github_client() -> GitHubClient:
    return GitHubClient(settings=get_configuration())


def get_analysis_service() -> AnalysisService:
    return AnalysisService(settings=get_configuration())


def get_report_store() -> ReportStore:
    return ReportStore()


def require_auth(
    api_key: str | None = Depends(_AUTH_HEADER),
    settings: Settings = Depends(get_configuration),
) -> str:
    """FastAPI dependency that enforces API-key authentication.

    - If ``settings.api_auth_key`` is ``None`` or empty, authentication is
      disabled (development mode) and the dependency returns immediately.
    - Otherwise the caller must supply a matching ``X-API-Key`` header.

    Returns the validated key (useful for audit logging).
    """
    # Never log the raw keys (neither the supplied nor the expected one).
    logger.debug(
        "require_auth: key_present=%s auth_enabled=%s",
        bool(api_key),
        bool(settings.api_auth_key),
    )
    expected = settings.api_auth_key
    if not expected:
        # Auth disabled — no key required.
        return ""
    if api_key is None:
        raise api_error(401, "Missing X-API-KEY header")
    # Use constant-time comparison to avoid timing side-channels.
    if not hmac.compare_digest(api_key, expected):
        raise api_error(403, "Invalid API key")
    return api_key
