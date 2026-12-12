"""Report API schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class FindingOut(BaseModel):
    """A finding as exposed over the API."""

    id: str
    title: str
    description: str = ""
    severity: str
    category: str
    file_path: str | None = None
    line_number: int | None = None
    evidence: str | None = None
    explanation: str | None = None
    suggested_fix: str | None = None
    confidence: float = 0.5
    detection_source: str = "scanner"
    extra: dict[str, Any] = Field(default_factory=dict)


class ReportListEntry(BaseModel):
    id: str
    repository: str
    branch: str
    commit_sha: str | None = None
    generated_at: str
    ai_provider: str = "mock"
    total_findings: int = 0
    top_severity: str | None = None


class ReportOut(BaseModel):
    """Full report response for ``GET /reports/{report_id}``."""

    id: str
    repository: str
    branch: str
    commit_sha: str | None = None
    generated_at: str
    generated_by: str = "gitshield"
    ai_provider: str = "mock"
    summary_text: str = ""
    summary: dict[str, Any] = Field(default_factory=dict)
    findings: list[FindingOut] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    ai_disclaimer: bool = True
    markdown_path: str | None = None
