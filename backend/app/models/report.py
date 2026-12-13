"""Report domain models."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from .finding import SEVERITY_RANK, Finding, Severity


class ReportSummary(BaseModel):
    """Aggregate counts for a report, used in list views."""

    total_findings: int = 0
    by_severity: dict[str, int] = Field(default_factory=dict)
    by_category: dict[str, int] = Field(default_factory=dict)
    by_source: dict[str, int] = Field(default_factory=dict)
    top_severity: Severity | None = None


class Report(BaseModel):
    """A full GitShield analysis report for one repository + branch."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:16])
    user_id: str | None = None
    repository: str
    branch: str
    commit_sha: str | None = None
    generated_at: str = ""
    generated_by: str = "gitshield"
    ai_provider: str = "mock"

    summary_text: str = ""
    summary: ReportSummary = Field(default_factory=ReportSummary)
    findings: list[Finding] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    ai_disclaimer: bool = True

    def counts(self) -> ReportSummary:
        """Compute the aggregate counts from the current findings."""
        by_severity: dict[str, int] = {}
        by_category: dict[str, int] = {}
        by_source: dict[str, int] = {}
        top: Severity | None = None
        for f in self.findings:
            by_severity[f.severity.value] = by_severity.get(f.severity.value, 0) + 1
            by_category[f.category.value] = by_category.get(f.category.value, 0) + 1
            by_source[f.detection_source.value] = by_source.get(f.detection_source.value, 0) + 1
            if top is None or SEVERITY_RANK[f.severity] < SEVERITY_RANK[top]:
                top = f.severity
        return ReportSummary(
            total_findings=len(self.findings),
            by_severity=by_severity,
            by_category=by_category,
            by_source=by_source,
            top_severity=top,
        )
