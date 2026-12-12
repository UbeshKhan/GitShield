"""Tests for report generation and the reports API."""

from __future__ import annotations

from pathlib import Path

from app.models import Severity
from app.services import build_report_from_finding_dicts, render_markdown


# --------------------------------------------------------------------- #
# Report builder (deterministic)
# --------------------------------------------------------------------- #
def _raw_findings() -> list[dict]:
    return [
        # duplicate pair (same key) — should collapse to one
        {
            "title": "Bare except swallows errors",
            "file_path": "a.py",
            "line_number": 3,
            "severity": "high",
            "category": "bug",
            "detection_source": "scanner",
            "evidence": "except:",
            "suggested_fix": "Catch specific exceptions.",
        },
        {
            "title": "Bare except swallows errors",
            "file_path": "a.py",
            "line_number": 3,
            "severity": "high",
            "category": "bug",
            "detection_source": "scanner",
        },
        {
            "title": "Hardcoded password",
            "file_path": "b.py",
            "line_number": 10,
            "severity": "critical",
            "category": "security",
            "detection_source": "scanner",
            "suggested_fix": "Move to an environment variable.",
        },
        {
            "title": "Loose == in JS",
            "file_path": "c.js",
            "line_number": 1,
            "severity": "low",
            "category": "quality",
            "detection_source": "scanner",
        },
        # invalid severity should coerce to medium
        {
            "title": "Mystery",
            "file_path": "d.py",
            "line_number": 1,
            "severity": "bogus",
            "category": "other",
            "detection_source": "scanner",
        },
        # absolute path should be stripped
        {
            "title": "Traversal",
            "file_path": "/etc/passwd",
            "line_number": 1,
            "severity": "medium",
            "category": "security",
            "detection_source": "scanner",
        },
    ]


def test_report_dedupes_and_prioritizes():
    report = build_report_from_finding_dicts(
        repository="o/r", branch="main", raw_findings=_raw_findings()
    )
    titles = [f.title for f in report.findings]
    # Dedup removed one "Bare except"
    assert titles.count("Bare except swallows errors") == 1
    # Most-severe first
    assert report.findings[0].severity == Severity.CRITICAL
    # Coerced severity
    assert next(f for f in report.findings if f.title == "Mystery").severity == Severity.MEDIUM
    # Traversal path stripped
    trav = next(f for f in report.findings if f.title == "Traversal")
    assert trav.file_path in (None, "")


def test_report_counts():
    report = build_report_from_finding_dicts(
        repository="o/r", branch="main", raw_findings=_raw_findings()
    )
    s = report.summary
    assert s.total_findings == 5
    assert s.by_severity.get("critical", 0) >= 1
    assert s.top_severity == Severity.CRITICAL


def test_report_renders_markdown(tmp_path):
    report = build_report_from_finding_dicts(
        repository="o/r", branch="main", raw_findings=_raw_findings()
    )
    out = render_markdown(report, str(tmp_path))
    text = Path(out).read_text(encoding="utf-8")
    assert text.startswith("# GitShield Report — o/r")
    assert "## Recommendations" in text
    assert "## Findings" in text
    assert "[CRITICAL]" in text or "Critical" in text


# --------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------- #
def test_reports_endpoint_lists_and_gets(client, service):
    out = service.execute("demo", "repo")
    lst = client.get("/reports").json()
    assert any(row["id"] == out.report.id for row in lst)

    full = client.get(f"/reports/{out.report.id}")
    assert full.status_code == 200
    body = full.json()
    assert body["repository"] == "demo/repo"
    assert body["findings"]
    # every finding has a detection_source field
    for f in body["findings"]:
        assert "detection_source" in f


def test_reports_unknown_id_404(client):
    assert client.get("/reports/nope").status_code == 404
