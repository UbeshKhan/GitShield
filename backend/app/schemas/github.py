"""GitHub-related API schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..config import normalize_owner_name


class OwnerNameValidation:
    """Reusable validator for owner/name query parameters."""

    @staticmethod
    def validate(owner: str, name: str) -> tuple[str, str]:
        return normalize_owner_name(owner, name)


class RepoMetaOut(BaseModel):
    """Metadata about a repository (no secrets, ever)."""

    owner: str
    name: str
    full_name: str
    default_branch: str = "main"
    branch: str = "main"
    description: str = ""
    language: str | None = None
    license: str | None = None
    stars: int = 0
    forks: int = 0
    open_issues: int = 0
    private: bool = False
    created_at: str | None = None
    updated_at: str | None = None
    size_kb: int | None = None
    topics: list[str] = Field(default_factory=list)


class BranchOut(BaseModel):
    name: str
    commit_sha: str | None = None
    protected: bool = False


class GitHubRepoResponse(BaseModel):
    """Response for ``GET /github/repository``."""

    repository: RepoMetaOut
    branches: list[BranchOut] = Field(default_factory=list)
    rate_limit_remaining: int | None = None
    authenticated: bool = False
