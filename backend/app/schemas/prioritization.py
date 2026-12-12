"""CP-17 prioritization API schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PriorityFactorOut(BaseModel):
    name: str
    points: float
    basis: str


class PriorityAssessmentOut(BaseModel):
    """Explainable priority assessment for one finding (API shape)."""

    finding_id: str
    title: str
    severity: str
    category: str
    detection_source: str
    score: float
    bucket: str
    factors: list[PriorityFactorOut] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    unknown_factors: list[str] = Field(default_factory=list)
    rationale: str = ""


class PrioritizationOut(BaseModel):
    """Response for ``GET /reports/{report_id}/priority``.

    ``findings`` is ordered by priority (score desc, deterministic tie-breaks).
    """

    report_id: str
    total_findings: int
    top_priority: str | None = None
    findings: list[PriorityAssessmentOut] = Field(default_factory=list)
    scoring_notes: list[str] = Field(default_factory=list)
    unknown_factors_legend: list[str] = Field(default_factory=list)
