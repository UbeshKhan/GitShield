"""Service layer: orchestration of the analysis pipeline and reports."""

from .analysis_service import AnalysisService, PipelineOutput
from .prioritization import (
    UNKNOWN_FACTORS,
    SCORING_NOTES,
    PriorityAssessment,
    PriorityFactor,
    assess_finding,
    prioritize_findings,
    prioritize_findings_dicts,
)
from .report_service import build_report_from_finding_dicts, dedupe_and_prioritize, render_markdown

__all__ = [
    "AnalysisService",
    "PipelineOutput",
    "build_report_from_finding_dicts",
    "dedupe_and_prioritize",
    "render_markdown",
    "assess_finding",
    "prioritize_findings",
    "prioritize_findings_dicts",
    "PriorityAssessment",
    "PriorityFactor",
    "UNKNOWN_FACTORS",
    "SCORING_NOTES",
]
