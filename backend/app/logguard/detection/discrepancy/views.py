"""UI-facing view models for pipeline discrepancies (CP-15).

Built from a `SourceSeriesAnalysis` plus the feature-owned incidents. The
shape mirrors what the Log Security dashboard needs (stages, expected /
observed counts, discrepancy percentage, first suspected stage, evidence and
confidence, severity, recovery status) so the existing dashboard only has to
render it. No dashboard file is modified here.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.logguard.detection.discrepancy.models import (
    DiscrepancyIncident,
    SourceSeriesAnalysis,
    WindowAnalysis,
)


class StageView(BaseModel):
    stage: str
    from_stage: str
    expected: int | None
    observed: int | None
    missing: int
    unexplained_missing: int
    duplicate_count: int
    discrepancy_pct: float
    state: Literal["confirmed", "suspected", "insufficient", "consistent"]
    confidence: float


class EvidenceView(BaseModel):
    kind: str
    description: str
    metrics: dict
    timestamp: str


class DiscrepancyView(BaseModel):
    pipeline_id: str
    source_id: str
    window_start: str
    window_end: str
    state: Literal["confirmed", "suspected", "insufficient", "consistent"]
    stages: list[StageView]
    missing_total: int
    discrepancy_pct: float
    first_discrepancy_stage: str | None
    location_certain: bool
    evidence: list[EvidenceView]
    # From the matching feature-owned incident, when one exists.
    priority: str | None = None
    confidence: float | None = None
    recovery_status: str = "not_recovered"
    incident_id: str | None = None
    incident_state: str | None = None
    detected_at: str | None = None


class IncidentView(BaseModel):
    id: str
    dedup_key: str
    pipeline_id: str
    source_id: str
    from_stage: str
    to_stage: str
    first_discrepancy_stage: str
    state: str
    priority: str
    status: str
    detected_at: str
    last_seen_at: str
    recovered_at: str | None
    occurrence_count: int
    peak_discrepancy_pct: float
    missing_total: int
    expected_total: int
    persistent: bool
    sudden: bool
    location_certain: bool
    confidence: float
    recovery_status: str
    revision: int
    evidence: list[EvidenceView] = Field(default_factory=list)


def _stages(window: WindowAnalysis) -> list[StageView]:
    return [
        StageView(
            stage=item.to_stage,
            from_stage=item.from_stage,
            expected=item.expected,
            observed=item.observed,
            missing=item.missing,
            unexplained_missing=item.unexplained_missing,
            duplicate_count=item.duplicate_count,
            discrepancy_pct=item.discrepancy_pct,
            state=item.state,
            confidence=item.confidence,
        )
        for item in window.transitions
    ]


def _evidence(items) -> list[EvidenceView]:
    return [
        EvidenceView(
            kind=item.kind,
            description=item.description,
            metrics=item.metrics_dict(),
            timestamp=item.timestamp.isoformat(),
        )
        for item in items
    ]


def view_for_window(
    analysis: SourceSeriesAnalysis,
    incidents: tuple[DiscrepancyIncident, ...] = (),
) -> DiscrepancyView:
    """Render the latest window of a source with its matching incident."""
    latest = analysis.latest
    if latest is None:
        raise ValueError("analysis has no windows")
    matching = [
        incident
        for incident in incidents
        if incident.pipeline_id == analysis.pipeline_id
        and incident.source_id == analysis.source_id
    ]
    lossy_transitions = {
        (item.from_stage, item.to_stage)
        for item in latest.transitions
        if item.state in ("confirmed", "suspected") and item.unexplained_missing > 0
    }
    # Prefer the open incident for a transition that is lossy in this window,
    # then any open incident, then the most recent one (a recovered incident).
    active = next(
        (
            incident
            for incident in matching
            if incident.status == "open"
            and (incident.from_stage, incident.to_stage) in lossy_transitions
        ),
        None,
    )
    if active is None:
        active = next((incident for incident in matching if incident.status == "open"), None)
    if active is None and matching:
        active = matching[0]
    return DiscrepancyView(
        pipeline_id=str(latest.pipeline_id),
        source_id=latest.source_id,
        window_start=latest.window_start.isoformat(),
        window_end=latest.window_end.isoformat(),
        state=latest.state,
        stages=_stages(latest),
        missing_total=latest.missing_total,
        discrepancy_pct=latest.discrepancy_pct,
        first_discrepancy_stage=latest.first_discrepancy_stage,
        location_certain=latest.location_certain,
        evidence=_evidence(latest.evidence),
        priority=active.priority if active else None,
        confidence=active.confidence if active else None,
        recovery_status=active.recovery_status if active else "not_recovered",
        incident_id=str(active.id) if active else None,
        incident_state=active.state if active else None,
        detected_at=active.detected_at.isoformat() if active else None,
    )


def incident_view(incident: DiscrepancyIncident) -> IncidentView:
    return IncidentView(
        id=str(incident.id),
        dedup_key=incident.dedup_key,
        pipeline_id=str(incident.pipeline_id),
        source_id=incident.source_id,
        from_stage=incident.from_stage,
        to_stage=incident.to_stage,
        first_discrepancy_stage=incident.first_discrepancy_stage,
        state=incident.state,
        priority=incident.priority,
        status=incident.status,
        detected_at=incident.detected_at.isoformat(),
        last_seen_at=incident.last_seen_at.isoformat(),
        recovered_at=incident.recovered_at.isoformat() if incident.recovered_at else None,
        occurrence_count=incident.occurrence_count,
        peak_discrepancy_pct=incident.peak_discrepancy_pct,
        missing_total=incident.missing_total,
        expected_total=incident.expected_total,
        persistent=incident.persistent,
        sudden=incident.sudden,
        location_certain=incident.location_certain,
        confidence=incident.confidence,
        recovery_status=incident.recovery_status,
        revision=incident.revision,
        evidence=_evidence(incident.evidence),
    )
