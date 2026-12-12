"""CP-17 unit tests: evidence-based vulnerability prioritization.

Covers: deterministic scoring, buckets, ordering, factor evidence,
unknown-factor recording, advisory/CVE bonus, cross-source bonus, provenance,
test-location penalty, and score capping.
"""

from __future__ import annotations

from app.models import (
    Category,
    DetectionSource,
    Finding,
    Severity,
)
from app.services.prioritization import (
    UNKNOWN_FACTORS,
    assess_finding,
    prioritize_findings,
)


def _finding(
    *,
    title: str = "issue",
    severity: Severity = Severity.HIGH,
    category: Category = Category.SECURITY,
    source: DetectionSource = DetectionSource.SCANNER,
    confidence: float = 0.9,
    extra: dict | None = None,
    file_path: str | None = None,
    evidence: str | None = None,
    description: str = "",
) -> Finding:
    return Finding(
        title=title,
        severity=severity,
        category=category,
        detection_source=source,
        confidence=confidence,
        extra=extra or {},
        file_path=file_path,
        evidence=evidence,
        description=description,
    )


# --------------------------------------------------------------------- #
# Scoring + buckets
# --------------------------------------------------------------------- #
def test_scanner_critical_is_immediate():
    a = assess_finding(_finding(severity=Severity.CRITICAL, confidence=0.95))
    # 50 (sev) + 19.0 (conf) + 10 (scanner) = 79 -> immediate
    assert a.score == 79.0
    assert a.bucket == "immediate"


def test_scanner_high_is_urgent():
    a = assess_finding(_finding(severity=Severity.HIGH, confidence=0.9))
    # 35 + 18 + 10 = 63 -> urgent
    assert a.score == 63.0
    assert a.bucket == "urgent"


def test_scanner_medium_is_planned():
    a = assess_finding(_finding(severity=Severity.MEDIUM, confidence=0.8))
    # 15 + 16 + 10 = 41 -> planned
    assert a.score == 41.0
    assert a.bucket == "planned"


def test_ai_critical_is_urgent_not_immediate():
    """AI findings carry no provenance bonus and must not outrank the
    equivalent scanner finding."""
    ai = assess_finding(
        _finding(
            title="ai",
            severity=Severity.CRITICAL,
            source=DetectionSource.AI,
            confidence=0.5,
        )
    )
    scanner = assess_finding(
        _finding(
            title="scanner",
            severity=Severity.CRITICAL,
            source=DetectionSource.SCANNER,
            confidence=0.95,
        )
    )
    # ai: 50 + 10.0 + 0 = 60 -> urgent. scanner: 79 -> immediate.
    assert ai.score == 60.0
    assert ai.bucket == "urgent"
    assert scanner.score == 79.0
    assert scanner.bucket == "immediate"
    # AI provenance must be explicit in evidence + unknown factors
    assert "AI-generated" in ai.rationale or "AI-generated" in "; ".join(
        e for e in ai.evidence
    )
    assert any("unverified" in u for u in ai.unknown_factors)


def test_low_severity_lands_in_planned_or_monitor_not_above():
    a = assess_finding(_finding(severity=Severity.LOW, confidence=0.95))
    # 5 + 19 + 10 = 34 -> planned
    assert a.bucket in ("planned", "monitor")
    assert a.score <= 34.0


def test_score_capped_at_100():
    f = _finding(
        title="cap",
        severity=Severity.CRITICAL,
        confidence=1.0,
        extra={
            "rule": "advisory_kb",
            "also_detected_by": "ai",
            "package": "requests",
            "pinned": "2.4.1",
        },
        evidence="requests==2.4.1",
        description="requests < 2.20.0 leaks Proxy-Authorization (CVE-2018-18612)",
    )
    a = assess_finding(f)
    # 50 + 20 + 10 + 10 + 5 = 95 -> immediate, but even a fully-loaded
    # critical scanner+cross+advisory at max confidence must not exceed 100.
    assert a.score <= 100.0
    assert a.bucket == "immediate"


def test_score_never_negative():
    a = assess_finding(
        _finding(
            title="penalty",
            severity=Severity.INFO,
            source=DetectionSource.AI,
            confidence=0.0,
            file_path="tests/test_thing.py",
        )
    )
    # 1 + 0 + 0 - 10 (test location) -> clamped to 0
    assert a.score == 0.0
    assert a.bucket == "deferred"


# --------------------------------------------------------------------- #
# Evidence + unknown factors
# --------------------------------------------------------------------- #
def test_unknown_factors_are_recorded_not_invented():
    a = assess_finding(_finding())
    joined = "\n".join(a.unknown_factors)
    for keyword in ("exploit availability: unknown", "reachability: unknown",
                    "CVSS: unknown", "deployment exposure: unknown"):
        assert keyword in joined, f"missing unknown-factor note: {keyword!r}"
    assert len(a.unknown_factors) == len(UNKNOWN_FACTORS)


def test_factors_carry_basis_strings():
    a = assess_finding(_finding(severity=Severity.HIGH, confidence=0.85))
    by_name = {f.name: f for f in a.factors}
    assert by_name["severity"].points == 35.0
    assert by_name["detection_confidence"].points == 17.0
    assert by_name["provenance"].points == 10.0
    for f in a.factors:
        assert f.basis, f"factor {f.name} must carry a basis"


def test_rationale_is_human_readable_and_deterministic():
    f = _finding()
    a1 = assess_finding(f)
    a2 = assess_finding(f)
    assert a1.rationale == a2.rationale
    assert f"score {a1.score:.0f}/100" in a1.rationale


# --------------------------------------------------------------------- #
# Advisory / CVE bonus
# --------------------------------------------------------------------- #
def test_advisory_cve_bonus_only_on_real_evidence():
    with_cve = assess_finding(
        _finding(
            title="vuln dep",
            severity=Severity.HIGH,
            category=Category.DEPENDENCY,
            extra={"rule": "advisory_kb", "package": "requests", "pinned": "2.4.1"},
            evidence="requests==2.4.1",
            description="requests < 2.20.0 (CVE-2018-18612)",
        )
    )
    without_cve = assess_finding(
        _finding(
            title="vuln dep no cve",
            severity=Severity.HIGH,
            category=Category.DEPENDENCY,
            extra={"rule": "unpinned_dependency"},
            evidence="pyyaml",
        )
    )
    assert with_cve.score == without_cve.score + 5.0
    assert any(
        f.name == "known_vulnerability_advisory" for f in with_cve.factors
    )
    assert not any(
        f.name == "known_vulnerability_advisory" for f in without_cve.factors
    )


def test_cve_mention_in_ai_free_text_is_not_confirmed():
    """A CVE string inside a plain AI finding is not advisory evidence."""
    ai = assess_finding(
        _finding(
            title="ai says cve",
            severity=Severity.HIGH,
            category=Category.SECURITY,
            source=DetectionSource.AI,
            extra={},  # no advisory_kb rule
            evidence="maybe CVE-2021-4426?",
        )
    )
    assert not any(f.name == "known_vulnerability_advisory" for f in ai.factors)


# --------------------------------------------------------------------- #
# Cross-source confirmation
# --------------------------------------------------------------------- #
def test_cross_source_bonus():
    plain = assess_finding(_finding(title="x"))
    cross = assess_finding(
        _finding(title="x", extra={"also_detected_by": "ai"})
    )
    assert cross.score == plain.score + 10.0
    assert any(f.name == "cross_source_confirmation" for f in cross.factors)


# --------------------------------------------------------------------- #
# Test-location penalty
# --------------------------------------------------------------------- #
def test_test_location_penalty():
    prod = assess_finding(_finding(title="p", file_path="app/views.py"))
    test = assess_finding(_finding(title="t", file_path="tests/test_views.py"))
    assert prod.score == test.score + 10.0
    assert any(f.name == "test_location" for f in test.factors)


# --------------------------------------------------------------------- #
# Ordering
# --------------------------------------------------------------------- #
def test_ordering_is_score_desc_then_severity_then_confidence():
    findings = [
        _finding(title="a", severity=Severity.MEDIUM, confidence=0.8),
        _finding(title="b", severity=Severity.CRITICAL, confidence=0.95),
        _finding(title="c", severity=Severity.HIGH, confidence=0.9),
        _finding(title="d", severity=Severity.LOW, confidence=0.95),
    ]
    ordered = prioritize_findings(findings)
    titles = [a.title for a in ordered]
    assert titles[0] == "b"
    # c (high, 0.9) > a (medium, 0.8) > d (low)
    assert "c" in titles[1:2]
    assert "a" in titles[2:3]
    assert titles[-1] == "d"


def test_ordering_is_deterministic_repeated_runs():
    findings = [
        _finding(title=str(i), severity=Severity.HIGH, confidence=0.9, extra={})
        for i in range(5)
    ]
    first = [a.title for a in prioritize_findings(findings)]
    for _ in range(3):
        again = [a.title for a in prioritize_findings(findings)]
        assert again == first


def test_priority_assessment_serializes_for_api():
    a = assess_finding(_finding())
    d = a.model_dump(mode="json")
    assert set(d) >= {
        "finding_id",
        "title",
        "score",
        "bucket",
        "factors",
        "evidence",
        "unknown_factors",
        "rationale",
    }
