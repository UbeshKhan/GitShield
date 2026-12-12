"""Analysis API schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class AnalysisStartRequest(BaseModel):
    """Request body for ``POST /analysis/start``."""

    owner: str = Field(..., max_length=100, description="GitHub owner/organization name")
    name: str = Field(..., max_length=100, description="Repository name")
    branch: str | None = Field(
        default=None,
        max_length=256,
        description="Branch name. Must not contain path traversal sequences.",
    )
    wait: bool = Field(
        default=False,
        description="Block until the analysis completes (useful for quick runs).",
    )

    @field_validator("owner", "name")
    @classmethod
    def _clean(cls, v: str) -> str:
        return v.strip()

    @field_validator("branch")
    @classmethod
    def _branch(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        # Branch names: no leading slash, no '..'; keep it simple.
        if v.startswith("/") or ".." in v:
            raise ValueError("invalid branch name: cannot start with '/' or contain '..'")
        if v.startswith(".."):
            raise ValueError("invalid branch name: cannot start with '..'")
        return v


class RunOut(BaseModel):
    """A single analysis run as returned to callers."""

    id: str
    owner: str
    name: str
    branch: str
    status: str
    plan: dict | None = None
    error: str | None = None
    report_id: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    created_at: str | None = None


class AnalysisStatusOut(BaseModel):
    """Status of a running/completed analysis."""

    id: str
    status: str
    owner: str
    name: str
    branch: str
    report_id: str | None = None
    error: str | None = None
    agents_run: list[str] = Field(default_factory=list)
    fallbacks: list[str] = Field(default_factory=list)
    markdown_path: str | None = None
