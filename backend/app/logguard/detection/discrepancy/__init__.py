"""Log Pipeline Discrepancy Detection (CP-15).

An isolated, additive feature of GitShield's Log Security module. It compares
stage-by-stage event counts across observation windows and reports where log
events first diverge, with evidence and a confidence level.

Nothing here modifies the frozen LogGuard contract: the detection engine,
routers, ORM models and dashboard are untouched. `adapter.py` bridges to the
frozen `DetectionEvidence` / `Incident` models when persistence is wired.

Public entry points
-------------------
``analyze_window``            compare all stages inside one window
``analyze_series``            persistence / sudden change / recovery for a source
``DiscrepancyTracker``        stateful dedup + recovery across evaluations
``observation_from_batch``    feed an ingested telemetry batch
``to_incident``               project onto the frozen Incident model
``build_router``              read-only API for the dashboard

See ``docs/logguard/PIPELINE_DISCREPANCY_INTERFACE.md`` for the integration
contract and the exact shared files that still need changes.
"""
from app.logguard.detection.discrepancy.adapter import (
    to_detection_evidence,
    to_incident,
)
from app.logguard.detection.discrepancy.adapter import (
    window_observation_from_batch as observation_from_batch,
)
from app.logguard.detection.discrepancy.analyzer import analyze_series, analyze_window
from app.logguard.detection.discrepancy.models import (
    DiscrepancyEvidence,
    DiscrepancyFinding,
    DiscrepancyIncident,
    DiscrepancyState,
    PipelineDefinition,
    SourceSeriesAnalysis,
    TransitionResult,
    WindowAnalysis,
    WindowObservation,
)
from app.logguard.detection.discrepancy.router import build_router
from app.logguard.detection.discrepancy.state import (
    DiscrepancyTracker,
    EvaluationResult,
    RetentionPolicy,
)
from app.logguard.detection.discrepancy.thresholds import DiscrepancyThresholds

__all__ = [
    "DiscrepancyEvidence",
    "DiscrepancyFinding",
    "DiscrepancyIncident",
    "DiscrepancyState",
    "DiscrepancyThresholds",
    "DiscrepancyTracker",
    "EvaluationResult",
    "PipelineDefinition",
    "RetentionPolicy",
    "SourceSeriesAnalysis",
    "TransitionResult",
    "WindowAnalysis",
    "WindowObservation",
    "analyze_series",
    "analyze_window",
    "build_router",
    "observation_from_batch",
    "to_detection_evidence",
    "to_incident",
]
