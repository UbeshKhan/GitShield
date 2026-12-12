"""GitHub REST API integration (httpx-based, token-authenticated)."""

from .client import GitHubAPIError, GitHubClient, RateLimitExceeded
from .file_fetcher import FileFetcher
from .repository import GitHubRepository, InvalidRepositoryError, validate_owner_name

__all__ = [
    "GitHubClient",
    "GitHubAPIError",
    "RateLimitExceeded",
    "GitHubRepository",
    "InvalidRepositoryError",
    "validate_owner_name",
    "FileFetcher",
]
