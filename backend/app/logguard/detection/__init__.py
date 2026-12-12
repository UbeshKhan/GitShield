"""Detection package (Person 2).

Implements the ten algorithms in LOGGUARD_DETECTION_SPEC.md §2 with the
frozen semantics of LOGGUARD_CONTRACT_TEST_MATRIX.md §2 (strict-`>`
thresholds, unexplained-loss formula, severity table).
"""
from app.logguard.detection.engine import DetectionResult, detect
from app.logguard.detection.thresholds import DetectionThresholds

__all__ = ["DetectionResult", "DetectionThresholds", "detect"]
