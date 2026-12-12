"""Security-informed vulnerability prioritization (CP-17).

Deterministic, evidence-based ranking of :class:`~app.models.Finding`
objects. The score is built **only** from signals that actually exist on the
finding and its provenance:

* ``severity``  — assigned by the scanners (critical > high > medium > low > info)
* ``confidence`` — the per-rule / per-provider confidence the detector reported
* ``detection_source`` — scanner (deterministic) > heuristic > ai (unverified)
* ``extra["also_detected_by"]`` — cross-source confirmation of the same issue
* advisory evidence — CVE ids that appear in the embedded dependency advisory
  knowledge-base notes (a *confirmed* known vulnerability for that pinned
  version)

What GitShield does **not** know is recorded explicitly as *unknown* instead
of being invented: public exploit/PoC availability, code reachability from
untrusted input, CVSS scores, and deployment exposure. A score is therefore
an explainable triage aid, not a claim that an exploit exists.

The model is deliberately boring: additive point factors, capped 0-100,
documented buckets, and a fully deterministic order so the same input always
produces the same ranking.
"""

from __future__ import annotations

import re
from typing import Any, Sequence

from pydantic import BaseModel, Field

from ..models import Category, DetectionSource, Finding, SEVERITY_RANK, Severity

# --------------------------------------------------------------------- #
# Scoring constants (documented, fixed — changes require a new version)
# --------------------------------------------------------------------- #

#: Base points from the scanner-assigned severity.
SEVERITY_BASE_POINTS: dict[Severity, float] = {
    Severity.CRITICAL: 50.0,
    Severity.HIGH: 35.0,
    Severity.MEDIUM: 15.0,
    Severity.LOW: 5.0,
    Severity.INFO: 1.0,
}

#: Detection confidence maps linearly onto 0..20 points.
CONFIDENCE_POINTS_MAX: float = 20.0

#: Provenance bonus. AI-detected findings get no bonus: they are unverified.
PROVENANCE_POINTS: dict[DetectionSource, float] = {
    DetectionSource.SCANNER: 10.0,
    DetectionSource.HEURISTIC: 5.0,
    DetectionSource.AI: 0.0,
}

#: Two independent detection sources agree on the same issue.
CROSS_SOURCE_POINTS: float = 10.0

#: A CVE from the embedded advisory KB is a confirmed known-vulnerability
#: reference for this exact pinned version.
ADVISORY_POINTS: float = 5.0

#: Location heuristic: test code rarely reaches production.
TEST_PATH_PENALTY: float = 10.0

#: Action buckets, evaluated top-down.
BUCKET_THRESHOLDS: tuple[tuple[float, str], ...] = (
    (70.0, "immediate"),
    (45.0, "urgent"),
    (20.0, "planned"),
    (5.0, "monitor"),
    (0.0, "deferred"),
)

#: Factors GitShield has no data for — recorded, never fabricated.
UNKNOWN_FACTORS: tuple[str, ...] = (
    "exploit availability: unknown — GitShield does not consult public "
    "exploit/PoC databases; a CVE reference means 'advisory issued', not "
    "'exploit available'",
    "code reachability: unknown — no taint or reachability analysis is "
    "performed; it is not known whether untrusted input can reach the flagged "
    "code",
    "CVSS: unknown — GitShield does not assign CVSS scores",
    "deployment exposure: unknown — whether the code runs in production, "
    "dev-only, or tooling is not tracked",
)

#: Human-readable notes attached to every prioritization response.
SCORING_NOTES: tuple[str, ...] = (
    "Scores are 0-100 triage aids built only from GitShield's own evidence "
    "(severity, detection confidence, provenance, cross-source confirmation, "
    "advisory KB). They are not CVSS and not an exploit-likelihood estimate.",
    "AI-detection findings are unverified hypotheses: they carry no "
    "provenance bonus and are flagged for human review before action.",
    "Unknown factors are listed per finding and in unknown_factors_legend; "
    "nothing in the score assumes exploit availability or reachability.",
)

_CVE_RE = re.compile(r"CVE-\d{4}-\d+(?:/\d+)*", re.IGNORECASE)
_TEST_DIR_RE = re.compile(r"(^|/)(tests?|__tests__|__mocks__|specs?)/")


# --------------------------------------------------------------------- #
# Models
# --------------------------------------------------------------------- #
class PriorityFactor(BaseModel):
    """One additive contribution to a finding's priority score."""

    name: str
    points: float
    basis: str  # the evidence/reason this factor applies


class PriorityAssessment(BaseModel):
    """Explainable priority assessment for a single finding."""

    finding_id: str
    title: str
    severity: str
    category: str
    detection_source: str
    score: float
    bucket: str
    factors: list[PriorityFactor] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    unknown_factors: list[str] = Field(default_factory=list)
    rationale: str = ""


# --------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------- #
def _bucket_for(score: float) -> str:
    for threshold, bucket in BUCKET_THRESHOLDS:
        if score >= threshold:
            return bucket
    return BUCKET_THRESHOLDS[-1][1]


def _looks_like_test_path(path: str) -> bool:
    base = path.rsplit("/", 1)[-1]
    if _TEST_DIR_RE.search(path):
        return True
    if base.startswith("test_"):
        return True
    return base.endswith(
        ("_test.py", "_test.js", "_test.ts", ".test.js", ".test.ts", ".spec.js", ".spec.ts")
    )


def _known_cves(finding: Finding) -> list[str]:
    """CVE ids that are *real evidence*: present in advisory-anchored text."""
    text = " ".join(
        part for part in (finding.evidence, finding.description, finding.explanation) if part
    )
    if not text:
        return []
    # Only trust CVE ids attached to advisory-anchored findings (embedded KB
    # notes) or dependency-category findings; a random "CVE" mention in a
    # free-text AI finding is not confirmed advisory evidence.
    if finding.extra.get("rule") == "advisory_kb" or finding.category == Category.DEPENDENCY:
        found = _CVE_RE.findall(text)
        return sorted({c.upper() for c in found})
    return []


# --------------------------------------------------------------------- #
# Core API
# --------------------------------------------------------------------- #
def assess_finding(finding: Finding) -> PriorityAssessment:
    """Score one finding from its real, available evidence only."""
    factors: list[PriorityFactor] = []

    base = SEVERITY_BASE_POINTS[finding.severity]
    factors.append(
        PriorityFactor(
            name="severity",
            points=base,
            basis=f"scanner-assigned severity '{finding.severity.value}'",
        )
    )

    conf_points = round(finding.confidence * CONFIDENCE_POINTS_MAX, 1)
    factors.append(
        PriorityFactor(
            name="detection_confidence",
            points=conf_points,
            basis=f"detection confidence {finding.confidence:.2f} reported by the "
            "detecting source",
        )
    )

    prov_points = PROVENANCE_POINTS.get(finding.detection_source, 0.0)
    if finding.detection_source == DetectionSource.SCANNER:
        prov_basis = "deterministic scanner rule (reproducible)"
    elif finding.detection_source == DetectionSource.HEURISTIC:
        prov_basis = "offline heuristic engine (reproducible)"
    else:
        prov_basis = "AI-generated (unverified — requires human review)"
    factors.append(
        PriorityFactor(
            name="provenance",
            points=prov_points,
            basis=prov_basis,
        )
    )

    other_source = finding.extra.get("also_detected_by")
    if other_source:
        factors.append(
            PriorityFactor(
                name="cross_source_confirmation",
                points=CROSS_SOURCE_POINTS,
                basis=f"same issue also detected independently by "
                f"'{other_source}' — two sources agree",
            )
        )

    cves = _known_cves(finding)
    if cves:
        factors.append(
            PriorityFactor(
                name="known_vulnerability_advisory",
                points=ADVISORY_POINTS,
                basis="known vulnerability confirmed: "
                + ", ".join(cves)
                + " referenced in GitShield's embedded advisory knowledge base "
                "(pinned version is below the advisory threshold)",
            )
        )

    test_penalty = 0.0
    if finding.file_path and _looks_like_test_path(finding.file_path):
        test_penalty = TEST_PATH_PENALTY
        factors.append(
            PriorityFactor(
                name="test_location",
                points=-test_penalty,
                basis=f"location '{finding.file_path}' looks like test code "
                "(exposure heuristic: test files rarely reach production)",
            )
        )

    raw = base + conf_points + prov_points
    if other_source:
        raw += CROSS_SOURCE_POINTS
    if cves:
        raw += ADVISORY_POINTS
    raw -= test_penalty
    score = max(0.0, min(100.0, round(raw, 1)))
    bucket = _bucket_for(score)

    unknown = list(UNKNOWN_FACTORS)
    if finding.detection_source == DetectionSource.AI:
        unknown.insert(
            0,
            "detection provenance: AI-generated — unverified hypothesis; "
            "confirm the flagged location manually before acting",
        )

    contributing = [f for f in factors if f.points != 0.0]
    rationale = (
        f"score {score:.0f}/100 -> '{bucket}' bucket. "
        + (
            "Contributors: "
            + "; ".join(f"{f.name}={f.points:+.1f}" for f in contributing)
            if contributing
            else "no positive contributors"
        )
        + f". {len(unknown)} factor(s) are recorded as unknown (not scored)."
    )

    return PriorityAssessment(
        finding_id=finding.id,
        title=finding.title,
        severity=finding.severity.value,
        category=finding.category.value,
        detection_source=finding.detection_source.value,
        score=score,
        bucket=bucket,
        factors=factors,
        evidence=[f.basis for f in factors],
        unknown_factors=unknown,
        rationale=rationale,
    )


def prioritize_findings(findings: Sequence[Finding]) -> list[PriorityAssessment]:
    """Score and deterministically order findings.

    Order: score (desc), then severity rank, then confidence (desc), then
    title, then id — a total order, so equal inputs always yield equal
    output.
    """
    pairs: list[tuple[Finding, PriorityAssessment]] = [
        (f, assess_finding(f)) for f in findings
    ]
    pairs.sort(
        key=lambda pair: (
            -pair[1].score,
            SEVERITY_RANK[pair[0].severity],
            -pair[0].confidence,
            pair[1].title,
            pair[0].id,
        )
    )
    return [a for _, a in pairs]


def prioritize_findings_dicts(
    raw_findings: Sequence[dict[str, Any]],
) -> list[PriorityAssessment]:
    """Convenience wrapper over raw finding dicts (API layer)."""
    findings = [
        f if isinstance(f, Finding) else Finding.model_validate(f)
        for f in raw_findings
    ]
    return prioritize_findings(findings)
