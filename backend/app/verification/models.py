"""Finding verification domain models.

Defines verification status, verification result metadata, and verification
record structures. Preserves original severity separately from verification
confidence and verification verdict.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ..models import Severity


class VerificationStatus(str, Enum):
    """Verdict of the finding verification engine."""

    CONFIRMED = "confirmed"
    LIKELY = "likely"
    UNCERTAIN = "uncertain"
    REJECTED = "rejected"


@dataclass
class VerificationResult:
    """Verification outcome for a single finding."""

    finding_id: str
    status: VerificationStatus
    original_severity: Severity
    verified_severity: Severity
    confidence: float = 0.5
    reasoning: str = ""
    evidence_found: str = ""
    cross_file_supported: bool = False
    source_context_present: bool = True
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "finding_id": self.finding_id,
            "status": self.status.value,
            "original_severity": self.original_severity.value,
            "verified_severity": self.verified_severity.value,
            "confidence": self.confidence,
            "reasoning": self.reasoning,
            "evidence_found": self.evidence_found,
            "cross_file_supported": self.cross_file_supported,
            "source_context_present": self.source_context_present,
            "extra": self.extra,
        }
