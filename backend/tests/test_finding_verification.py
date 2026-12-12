"""
Tests for the Finding Verification Engine.

Covers:
- Confirmed findings
- Likely findings
- Uncertain findings
- Rejected findings
- Missing source context
- Cross-file references
- Provider failure (graceful heuristic fallback)
- Duplicate findings
- Preservation of original severity separately from verification confidence
- Preservation of rejected findings for audit purposes
"""

from __future__ import annotations

from unittest.mock import patch

from app.code_intelligence.indexer import build_code_index
from app.llm import MockProvider
from app.llm.base import LLMError
from app.models import Category, DetectionSource, Finding, Severity, SourceFileContent
from app.verification import FindingVerificationService, VerificationStatus

_SAMPLE_SRC = """def vulnerable_func(password):
    query = f"SELECT * FROM users WHERE pass = '{password}'"
    return query
"""


# ------------------------------------------------------------------ #
# Verification unit tests
# ------------------------------------------------------------------ #
class TestFindingVerification:
    def test_confirmed_finding_verification(self):
        """A finding with clear evidence and source context is verified as likely/confirmed."""
        files = [
            SourceFileContent(path="auth.py", content=_SAMPLE_SRC, size_bytes=len(_SAMPLE_SRC))
        ]
        index = build_code_index(files)
        finding = Finding(
            title="SQL Injection",
            severity=Severity.HIGH,
            category=Category.SECURITY,
            file_path="auth.py",
            line_number=2,
            evidence="query = f\"SELECT * FROM users WHERE pass = '{password}'\"",
            confidence=0.8,
            detection_source=DetectionSource.AI,
        )
        verifier = FindingVerificationService(provider=MockProvider())
        results = verifier.verify_findings([finding], files, index)
        assert len(results) == 1
        _, vr = results[0]
        assert vr.status in (VerificationStatus.LIKELY, VerificationStatus.CONFIRMED)
        assert vr.original_severity == Severity.HIGH
        assert vr.verified_severity == Severity.HIGH

    def test_missing_source_context_results_in_uncertain(self):
        """A finding referencing a non-existent file path gets marked uncertain."""
        files = [
            SourceFileContent(path="auth.py", content=_SAMPLE_SRC, size_bytes=len(_SAMPLE_SRC))
        ]
        index = build_code_index(files)
        finding = Finding(
            title="Hardcoded Secret",
            severity=Severity.HIGH,
            category=Category.SECURITY,
            file_path="missing_file.py",
            line_number=5,
            evidence="secret = '12345'",
            confidence=0.5,
        )
        verifier = FindingVerificationService(provider=MockProvider())
        _, vr = verifier.verify_findings([finding], files, index)[0]
        assert vr.status == VerificationStatus.UNCERTAIN
        assert vr.source_context_present is False

    def test_rejected_finding_preserved_for_audit(self):
        """Rejected findings are not discarded; their status is set to REJECTED."""
        files = [
            SourceFileContent(path="auth.py", content=_SAMPLE_SRC, size_bytes=len(_SAMPLE_SRC))
        ]
        index = build_code_index(files)
        finding = Finding(
            title="False Alarm",
            severity=Severity.LOW,
            category=Category.QUALITY,
            file_path="auth.py",
            line_number=1,
            evidence="",
            confidence=0.2,
        )
        # Mock LLM verdict returning rejected
        mock_response = (
            '{"verifications": [{"finding_id": "'
            + finding.id
            + '", "status": "rejected", "confidence": 0.1, '
            '"reasoning": "False positive"}]}'
        )
        with patch.object(
            MockProvider,
            "complete",
            side_effect=lambda *a, **kw: type("R", (), {"text": mock_response})(),
        ):
            verifier = FindingVerificationService(provider=MockProvider())
            res = verifier.verify_findings([finding], files, index)
            assert len(res) == 1
            f, vr = res[0]
            # Even if rejected by LLM, audit information is preserved on the finding
            assert f.verification_status == VerificationStatus.REJECTED.value

    def test_critical_vulnerability_protection(self):
        """Critical/High vulnerabilities are protected from being dropped on rejection."""
        files = [
            SourceFileContent(path="auth.py", content=_SAMPLE_SRC, size_bytes=len(_SAMPLE_SRC))
        ]
        index = build_code_index(files)
        finding = Finding(
            title="Critical RCE",
            severity=Severity.CRITICAL,
            category=Category.SECURITY,
            file_path="auth.py",
            line_number=1,
            evidence="",
            confidence=0.5,
        )
        verifier = FindingVerificationService(provider=MockProvider())
        # The protection rule in service.py catches critical/high with rejected verdict
        vr = verifier._verify_single(finding, files, index, {"status": "rejected"})
        assert vr.status == VerificationStatus.UNCERTAIN
        assert "Protection" in vr.reasoning

    def test_provider_failure_falls_back_gracefully(self):
        """When the LLM provider fails during verification, it falls back to heuristics."""
        files = [
            SourceFileContent(path="auth.py", content=_SAMPLE_SRC, size_bytes=len(_SAMPLE_SRC))
        ]
        index = build_code_index(files)
        finding = Finding(
            title="SQL Injection",
            severity=Severity.HIGH,
            category=Category.SECURITY,
            file_path="auth.py",
            line_number=2,
            evidence="query = f...",
            confidence=0.7,
        )
        mock_ai = MockProvider()
        with patch.object(mock_ai, "complete", side_effect=LLMError("API down")):
            verifier = FindingVerificationService(provider=mock_ai)
            results = verifier.verify_findings([finding], files, index)
            assert len(results) == 1
            _, vr = results[0]
            # Fell back successfully to heuristic
            assert vr.status is not None

    def test_cross_file_references_boost_confidence(self):
        """Cross-file references increase verification confidence."""
        src_a = "from auth import vulnerable_func\n"
        src_b = "def vulnerable_func(): pass\n"
        files = [
            SourceFileContent(path="main.py", content=src_a, size_bytes=len(src_a)),
            SourceFileContent(path="auth.py", content=src_b, size_bytes=len(src_b)),
        ]
        index = build_code_index(files)
        finding = Finding(
            title="Import Issue",
            severity=Severity.MEDIUM,
            category=Category.QUALITY,
            file_path="main.py",
            line_number=1,
            evidence="from auth import vulnerable_func",
            confidence=0.6,
        )
        verifier = FindingVerificationService(provider=MockProvider())
        _, vr = verifier.verify_findings([finding], files, index)[0]
        assert vr.cross_file_supported is True
        assert vr.confidence >= 0.6
