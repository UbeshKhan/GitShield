"""LogGuard shared model package.

Re-exports the nine frozen model classes (matrix §1). Order matters only to
satisfy import dependencies: pipeline -> telemetry/detection -> incident.
"""
from app.logguard.models.pipeline import Pipeline, PipelineStage
from app.logguard.models.telemetry import TelemetryBatch, TelemetryEvent, SimulationScenario
from app.logguard.models.detection import DetectionEvidence
from app.logguard.models.incident import Incident, RootCauseExplanation
from app.logguard.models.collector import Collector

__all__ = [
    "Pipeline",
    "PipelineStage",
    "TelemetryEvent",
    "TelemetryBatch",
    "SimulationScenario",
    "DetectionEvidence",
    "RootCauseExplanation",
    "Incident",
    "Collector",
]
