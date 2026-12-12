"""Report construction and rendering.

``build_report_from_finding_dicts`` is the deterministic report builder used
by the mock / fallback path (and as a backfill for LLM narratives).
``render_markdown`` writes a human-readable report to disk.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..models import (
    SEVERITY_RANK,
    Category,
    DetectionSource,
    Finding,
    Report,
    Severity,
)

logger = logging.getLogger(__name__)

_SEVERITY_LABEL = {
    Severity.CRITICAL: "Critical",
    Severity.HIGH: "High",
    Severity.MEDIUM: "Medium",
    Severity.LOW: "Low",
    Severity.INFO: "Info",
}


def _finding_from_dict(item: dict[str, Any]) -> Finding | None:
    """Validate a raw dict into a Finding; return None when invalid."""
    if not isinstance(item, dict):
        return None
    try:
        sev = Severity(str(item.get("severity", "medium")).lower())
    except ValueError:
        sev = Severity.MEDIUM
    try:
        cat = Category(str(item.get("category", "other")).lower())
    except ValueError:
        cat = Category.OTHER
    try:
        src = DetectionSource(str(item.get("detection_source", "scanner")).lower())
    except ValueError:
        src = DetectionSource.SCANNER

    path = item.get("file_path")
    path = str(path).strip() if path else None
    # Defensive: strip traversal / absolute paths.
    if path and (path.startswith("/") or ".." in path.split("/")):
        path = None

    line = item.get("line_number")
    try:
        line = int(line) if line is not None else None
        if line is not None and line < 1:
            line = None
    except (TypeError, ValueError):
        line = None

    conf = item.get("confidence")
    try:
        conf = float(conf) if conf is not None else 0.5
    except (TypeError, ValueError):
        conf = 0.5
    conf = max(0.0, min(1.0, conf))

    return Finding(
        title=str(item.get("title") or "Untitled finding")[:200],
        description=str(item.get("description") or "")[:2000],
        severity=sev,
        category=cat,
        file_path=path,
        line_number=line,
        evidence=str(item.get("evidence") or "")[:500],
        explanation=str(item.get("explanation") or "")[:2000],
        suggested_fix=str(item.get("suggested_fix") or "")[:2000],
        confidence=conf,
        detection_source=src,
        verification_status=str(item.get("verification_status") or "uncertain"),
        verification_confidence=float(item.get("verification_confidence", 0.5)),
        verification_reasoning=str(item.get("verification_reasoning") or ""),
        extra=dict(item.get("extra") or {}),
    )


def dedupe_and_prioritize(findings: list[Finding]) -> list[Finding]:
    """De-duplicate by stable key, then sort by severity then confidence."""
    seen: dict[str, Finding] = {}
    for f in findings:
        k = f.key()
        existing = seen.get(k)
        if existing is None:
            seen[k] = f
        else:
            # Keep the higher-confidence / more-severe variant.
            better = (
                f
                if (f.confidence, -SEVERITY_RANK[f.severity])
                > (
                    existing.confidence,
                    -SEVERITY_RANK[existing.severity],
                )
                else existing
            )
            # Merge provenance: if the two findings came from different
            # detection sources, note which other source also found this.
            if f.detection_source != existing.detection_source:
                other = "ai" if better.detection_source == DetectionSource.SCANNER else "scanner"
                better.extra["also_detected_by"] = other
            seen[k] = better
    ordered = sorted(
        seen.values(),
        key=lambda f: (SEVERITY_RANK[f.severity], -f.confidence),
    )
    return ordered


def _risk_score(findings: list[Finding]) -> int:
    """Compute a 0–100 risk score from the current findings.

    Weights: CRITICAL=10, HIGH=5, MEDIUM=2, LOW=0.5, INFO=0.1.
    Capped at 100 so a single repo with many critical findings does not
    overflow the scale.
    """
    if not findings:
        return 0
    _W = {
        Severity.CRITICAL: 10,
        Severity.HIGH: 5,
        Severity.MEDIUM: 2,
        Severity.LOW: 0.5,
        Severity.INFO: 0.1,
    }
    total = sum(_W[f.severity] for f in findings)
    return min(100, round(total))


def _default_summary_text(report: Report) -> str:
    s = report.summary
    top = s.top_severity or Severity.INFO
    n = s.total_findings
    files = len({f.file_path for f in report.findings if f.file_path})
    score = _risk_score(report.findings)
    parts = [
        f"GitShield analysed {report.repository} (branch {report.branch!r}) "
        f"and found {n} issue(s) across {files} file(s). Risk score: {score}/100.",
    ]
    if n == 0:
        parts.append("No issues were detected by the configured agents and scanners.")
    else:
        highest = _SEVERITY_LABEL[top]
        counts = ", ".join(f"{v} {k.lower()}" for k, v in s.by_severity.items())
        cat_counts = ", ".join(f"{v} {k}" for k, v in s.by_category.items())
        parts.append(
            f"The most severe finding is {highest.lower()} severity. "
            f"Breakdown: {counts}. By category: {cat_counts}."
        )
        # Show top critical/high findings first, fall back to overall top 3.
        top_findings = [
            f for f in report.findings if f.severity in (Severity.CRITICAL, Severity.HIGH)
        ][:3]
        if not top_findings:
            top_findings = report.findings[:3]
        if top_findings:
            lines = "\n".join(
                f"- [{f.severity.value.upper()}] {f.title}"
                + (f" ({f.file_path})" if f.file_path else "")
                for f in top_findings
            )
            parts.append("Top findings:\n" + lines)
    return "\n\n".join(parts)


def _default_recommendations(findings: list[Finding]) -> list[str]:
    """Build prioritised recommendations grouped by category.

    CRITICAL and HIGH findings always appear; MEDIUM is included when
    there are fewer than 15 total recommendations so it does not drown out
    the urgent items.
    """
    by_cat: dict[Category, list[Finding]] = {}
    for f in findings:
        if f.severity in (Severity.CRITICAL, Severity.HIGH, Severity.MEDIUM):
            by_cat.setdefault(f.category, []).append(f)

    recs: list[str] = []
    # Order: security first, then bugs, dependencies, quality.
    for cat in (Category.SECURITY, Category.BUG, Category.DEPENDENCY, Category.QUALITY):
        cat_findings = by_cat.get(cat, [])
        if not cat_findings:
            continue
        for f in cat_findings[:5]:
            target = (
                f"{f.file_path}:{f.line_number}" if f.file_path and f.line_number else f.file_path
            )
            where = f" at {target}" if target else ""
            fix = f.suggested_fix or "review and remediate"
            recs.append(f"[{cat.value.upper()}] Fix: {f.title}{where} — {fix}")
    return recs[:15]


def build_report_from_finding_dicts(
    *,
    repository: str,
    branch: str = "main",
    raw_findings: list[Any],
    ai_provider: str = "mock",
    commit_sha: str | None = None,
    summary_text: str | None = None,
    recommendations: list[str] | None = None,
) -> Report:
    """Build a final Report from a list of raw finding dicts.

    Used by the deterministic (mock / fallback) path and to backfill
    LLM-produced narratives when they are missing fields.
    """
    findings: list[Finding] = []
    for item in raw_findings:
        f = _finding_from_dict(item)
        if f is not None:
            findings.append(f)
    ordered = dedupe_and_prioritize(findings)

    report = Report(
        repository=repository,
        branch=branch,
        commit_sha=commit_sha,
        generated_at=datetime.now(UTC).isoformat(),
        ai_provider=ai_provider,
        findings=ordered,
    )
    report.summary = report.counts()
    report.summary_text = summary_text or _default_summary_text(report)
    report.recommendations = (
        recommendations if recommendations is not None else _default_recommendations(ordered)
    )
    return report


# --------------------------------------------------------------------- #
# Markdown rendering
# --------------------------------------------------------------------- #
def render_markdown(report: Report, out_dir: str) -> str:
    """Render the report to Markdown; returns the written file path."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9.-]+", "_", f"{report.repository}_{report.branch}")
    ts = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    path = out / f"gitshield_{slug}_{ts}.md"

    s = report.summary
    lines: list[str] = [
        f"# GitShield Report — {report.repository}",
        "",
        f"- Branch: `{report.branch}`",
        f"- Generated: {report.generated_at}",
        f"- AI provider: {report.ai_provider}",
        f"- Total findings: {s.total_findings}",
        f"- Top severity: {(_SEVERITY_LABEL[s.top_severity] if s.top_severity else 'None')}",
        "",
        "## Summary",
        "",
        report.summary_text,
        "",
        "## Recommendations",
        "",
    ]
    if report.recommendations:
        lines += [f"{i}. {r}" for i, r in enumerate(report.recommendations, start=1)]
    else:
        lines.append("- No prioritized recommendations.")
    lines += [
        "",
        "## Findings",
        "",
    ]
    if not report.findings:
        lines.append("_No findings._")
    else:
        for i, f in enumerate(report.findings, start=1):
            loc = (
                f"{f.file_path}:{f.line_number}"
                if f.file_path and f.line_number
                else (f.file_path or "(repository-wide)")
            )
            lines += [
                f"### {i}. [{_SEVERITY_LABEL[f.severity].upper()}] {f.title}",
                "",
                f"- **Location:** `{loc}`",
                f"- **Category:** {f.category.value}  ",
                f"- **Detected by:** {f.detection_source.value} (confidence {f.confidence:.2f})",
                f"- **Verification:** `{f.verification_status}` "
                f"(confidence {f.verification_confidence:.2f})"
                + (f" — {f.verification_reasoning}" if f.verification_reasoning else ""),
            ]
            if f.description:
                lines += ["", f.description]
            if f.evidence:
                lines += ["", "```", f.evidence, "```"]
            if f.explanation:
                lines += ["", f"**Why:** {f.explanation}"]
            if f.suggested_fix:
                lines += ["", f"**Fix:** {f.suggested_fix}"]
            lines += ["", "---", ""]
    if report.ai_disclaimer:
        lines += [
            "> [!NOTE]",
            "> Findings marked `ai` were produced by a language model and have not been",
            "> independently verified. Findings marked `scanner` / `heuristic` come from",
            "> deterministic rules and are reproducible. GitShield does not modify the analysed",
            "> repository in any way.",
        ]
    path.write_text("\n".join(lines), encoding="utf-8")
    return str(path)
