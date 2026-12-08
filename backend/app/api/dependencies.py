"""FastAPI dependency providers.

Central place to build and cache long-lived objects (settings, the
database, the GitHub client, and the analysis service) so routes stay
thin and tests can override them easily.
"""

from __future__ import annotations

from ..config import Settings, get_settings
from ..github_integration import GitHubClient
from ..services import AnalysisService
from ..storage import ReportStore


def get_configuration() -> Settings:
    return get_settings()


def get_github_client() -> GitHubClient:
    return GitHubClient(settings=get_configuration())


def get_analysis_service() -> AnalysisService:
    return AnalysisService(settings=get_configuration())


def get_report_store() -> ReportStore:
    return ReportStore()
