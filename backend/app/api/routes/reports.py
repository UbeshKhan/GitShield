"""Report endpoints: list reports and fetch one by id."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ...schemas import (
    FindingOut,
    PrioritizationOut,
    PriorityAssessmentOut,
    ReportListEntry,
    ReportOut,
)
from ...services import UNKNOWN_FACTORS, SCORING_NOTES, prioritize_findings
from ...storage import ReportStore
from ..dependencies import get_report_store, require_user

router = APIRouter()


def _to_entry(row: dict, total: int = 0, top: str | None = None) -> ReportListEntry:
    return ReportListEntry(
        id=row["id"],
        repository=row["repository"],
        branch=row.get("branch", "main"),
        commit_sha=row.get("commit_sha"),
        generated_at=row.get("generated_at", ""),
        ai_provider=row.get("ai_provider", "mock"),
        total_findings=total,
        top_severity=top,
    )


@router.get("", response_model=list[ReportListEntry])
def list_reports(
    repository: str | None = None,
    store: ReportStore = Depends(get_report_store),
    user: dict = Depends(require_user),
) -> list[ReportListEntry]:
    """List the current user's reports, most recent first."""
    rows = store.list(repository=repository, user_id=user["id"])
    entries: list[ReportListEntry] = []
    for r in rows:
        full = store.get(r["id"])
        total = 0
        top = None
        if full:
            total = full.get("summary", {}).get("total_findings", 0)
            top = full.get("summary", {}).get("top_severity")
        entries.append(_to_entry(r, total, top))
    return entries


@router.get("/{report_id}", response_model=ReportOut)
def get_report(
    report_id: str,
    store: ReportStore = Depends(get_report_store),
    user: dict = Depends(require_user),
) -> ReportOut:
    """Fetch a full report by id (owner only; others get 404)."""
    raw = store.get(report_id, user_id=user["id"])
    if raw is None:
        raise HTTPException(status_code=404, detail=f"report {report_id!r} not found")
    # Re-hydrate via the model so we get a validated ReportOut.
    report = store.to_report(raw)
    out = ReportOut(
        id=report.id,
        repository=report.repository,
        branch=report.branch,
        commit_sha=report.commit_sha,
        generated_at=report.generated_at,
        generated_by=report.generated_by,
        ai_provider=report.ai_provider,
        summary_text=report.summary_text,
        summary=report.summary.model_dump(mode="json"),
        findings=[FindingOut(**f.model_dump(mode="json")) for f in report.findings],
        recommendations=report.recommendations,
        ai_disclaimer=report.ai_disclaimer,
        markdown_path=raw.get("markdown_path"),
    )
    return out


@router.get("/{report_id}/priority", response_model=PrioritizationOut)
def get_report_priority(
    report_id: str,
    store: ReportStore = Depends(get_report_store),
    user: dict = Depends(require_user),
) -> PrioritizationOut:
    """Security-informed prioritization of a report's findings (CP-17).

    Deterministic, evidence-based ranking: each finding carries a 0-100
    score, an action bucket, the additive factors that produced it, and the
    factors GitShield does *not* know (exploit availability, reachability,
    CVSS, deployment exposure) — recorded, not invented.
    """
    raw = store.get(report_id, user_id=user["id"])
    if raw is None:
        raise HTTPException(status_code=404, detail=f"report {report_id!r} not found")
    report = store.to_report(raw)
    assessments = prioritize_findings(report.findings)
    findings_out = [
        PriorityAssessmentOut.model_validate(a.model_dump(mode="json")) for a in assessments
    ]
    return PrioritizationOut(
        report_id=report.id,
        total_findings=len(findings_out),
        top_priority=findings_out[0].bucket if findings_out else None,
        findings=findings_out,
        scoring_notes=list(SCORING_NOTES),
        unknown_factors_legend=list(UNKNOWN_FACTORS),
    )
