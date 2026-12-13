"""GitHub metadata routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from ...config import Settings, get_settings, normalize_owner_name
from ...github_integration import GitHubAPIError, GitHubClient, GitHubRepository
from ...schemas import BranchOut, GitHubRepoResponse, RepoMetaOut
from ..dependencies import get_github_client, require_user

router = APIRouter()


@router.get("/repository", response_model=GitHubRepoResponse)
def repository(
    owner: str = Query(..., min_length=1, max_length=100),
    name: str = Query(..., min_length=1, max_length=100),
    branch: str | None = Query(default=None, max_length=200),
    client: GitHubClient = Depends(get_github_client),
    settings: Settings = Depends(get_settings),
    _user: dict = Depends(require_user),
) -> GitHubRepoResponse:
    """Fetch repository metadata and branch list.

    Read-only. The GitHub token is never returned or logged.
    """
    try:
        owner, name = normalize_owner_name(owner, name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid repository reference: {exc}") from exc

    repo = GitHubRepository(owner, name, branch or "main")
    try:
        meta_payload = client.get_repo(owner, name)
        branches_payload = client.get_branches(owner, name)
    except GitHubAPIError as exc:
        status = exc.status or 502
        # Map GitHub 404 -> 404, 401/403 -> 403/404, else 502.
        if status in (404, 401, 403):
            raise HTTPException(status_code=status, detail=f"GitHub error: {exc}") from exc
        raise HTTPException(status_code=502, detail=f"GitHub error: {exc}") from exc
    finally:
        client.close()

    meta = repo.metadata_from_payload(meta_payload)
    branches = repo.branches_from_payload(branches_payload)

    # Resolve a default branch if none was supplied.
    if branch is None:
        meta.branch = meta.default_branch

    return GitHubRepoResponse(
        repository=RepoMetaOut(
            owner=meta.owner,
            name=meta.name,
            full_name=meta.full_name,
            default_branch=meta.default_branch,
            branch=meta.branch,
            description=meta.description,
            language=meta.language,
            license=meta.license,
            stars=meta.stars,
            forks=meta.forks,
            open_issues=meta.open_issues,
            private=meta.private,
            created_at=meta.created_at,
            updated_at=meta.updated_at,
            size_kb=meta.size_kb,
            topics=meta.topics,
        ),
        branches=[BranchOut(**b.model_dump()) for b in branches],
        authenticated=client.authenticated(),
    )
