"""High-level repository abstraction.

Turns the raw GitHub REST payloads into :class:`RepoMeta` /
:class:`BranchInfo` domain objects, and validates owner/name inputs so they
are safe to interpolate into URLs.
"""

from __future__ import annotations

import re
from typing import Any

from ..config import normalize_owner_name
from ..models import BranchInfo, RepoMeta

#: GitHub's documented owner/name rules (kept strict on purpose).
_VALID_IDENT = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")


class InvalidRepositoryError(ValueError):
    """Raised when a repository reference cannot be validated."""


def validate_owner_name(owner: str, name: str) -> tuple[str, str]:
    """Validate + normalize a GitHub owner/name pair.

    Raises :class:`InvalidRepositoryError` for anything that is not a legal
    GitHub identifier, which prevents URL-injection via the API layer.
    """
    try:
        return normalize_owner_name(owner, name)
    except ValueError as exc:
        raise InvalidRepositoryError(str(exc)) from exc


def _clean_license(payload: Any) -> str | None:
    if not payload:
        return None
    if isinstance(payload, str):
        return payload
    spdx = payload.get("spdx_id")
    return spdx if spdx not in (None, "NOASSERTION") else payload.get("name")


class GitHubRepository:
    """Read-only handle to a single GitHub repository."""

    def __init__(self, owner: str, name: str, branch: str = "main") -> None:
        self.owner, self.name = validate_owner_name(owner, name)
        self.branch = branch or "main"

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    def metadata_from_payload(self, payload: dict[str, Any]) -> RepoMeta:
        """Map a ``GET /repos/{owner}/{name}`` payload to a :class:`RepoMeta`."""
        default_branch = payload.get("default_branch") or "main"
        return RepoMeta(
            owner=self.owner,
            name=self.name,
            full_name=self.full_name,
            default_branch=default_branch,
            branch=self.branch,
            description=payload.get("description") or "",
            language=(payload.get("language") or None),
            license=_clean_license(payload.get("license")),
            stars=int(payload.get("stargazers_count") or 0),
            forks=int(payload.get("forks_count") or 0),
            open_issues=int(payload.get("open_issues_count") or 0),
            private=bool(payload.get("private", False)),
            created_at=payload.get("created_at"),
            updated_at=payload.get("updated_at"),
            size_kb=payload.get("size"),
            topics=list(payload.get("topics") or []),
        )

    def branches_from_payload(self, payload: list[dict[str, Any]]) -> list[BranchInfo]:
        """Map a ``GET /repos/{owner}/{name}/branches`` payload."""
        out: list[BranchInfo] = []
        for b in payload:
            out.append(
                BranchInfo(
                    name=b.get("name", ""),
                    commit_sha=(b.get("commit") or {}).get("sha"),
                    protected=bool(b.get("protected", False)),
                )
            )
        return out
