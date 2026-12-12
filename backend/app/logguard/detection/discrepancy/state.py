"""Stateful discrepancy tracking: deduplication and recovery (CP-15).

The analyzer is pure. This tracker keeps per-source window history and turns
findings into feature-owned incidents with stable identity:

* one open incident per ``(pipeline, source, transition)`` — repeats update
  it, they never create a duplicate;
* a recovered transition closes its incident with recovery evidence;
* open incidents whose telemetry becomes incomplete stay open and are marked
  ``unverified`` instead of being closed (we never assume recovery).

The store is in memory. Persistence is an integration step; the interface doc
lists the exact DDL the host needs (no shared table is modified here).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from app.logguard.detection.discrepancy.analyzer import analyze_series
from app.logguard.detection.discrepancy.models import (
    DiscrepancyFinding,
    DiscrepancyIncident,
    PipelineDefinition,
    SourceSeriesAnalysis,
    WindowObservation,
)
from app.logguard.detection.discrepancy.thresholds import DiscrepancyThresholds

PRIORITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class EvaluationResult:
    """What changed when the tracker was evaluated."""

    analyses: tuple[SourceSeriesAnalysis, ...] = ()
    new_incidents: tuple[DiscrepancyIncident, ...] = ()
    updated_incidents: tuple[DiscrepancyIncident, ...] = ()
    recovered_incidents: tuple[DiscrepancyIncident, ...] = ()
    open_incidents: tuple[DiscrepancyIncident, ...] = ()


@dataclass
class _SourceHistory:
    observations: dict[datetime, WindowObservation] = field(default_factory=dict)


class DiscrepancyProvider(Protocol):
    """Read-only view the API/dashboard adapter consumes."""

    def list_incidents(self) -> tuple[DiscrepancyIncident, ...]: ...

    def list_analyses(self) -> tuple[SourceSeriesAnalysis, ...]: ...


class DiscrepancyTracker:
    """Accumulate observations, then evaluate discrepancies per source."""

    def __init__(
        self,
        definition: PipelineDefinition,
        thresholds: DiscrepancyThresholds | None = None,
    ) -> None:
        self._definition = definition
        self._thresholds = thresholds or DiscrepancyThresholds()
        self._history: dict[str, _SourceHistory] = {}
        self._incidents: dict[str, DiscrepancyIncident] = {}
        self._open: dict[str, DiscrepancyIncident] = {}
        self._analyses: dict[str, SourceSeriesAnalysis] = {}

    # -- input ------------------------------------------------------------
    def record(self, observation: WindowObservation) -> None:
        """Add or merge one window sample (re-deliveries of a window merge)."""
        if observation.pipeline_id != self._definition.pipeline_id:
            raise ValueError("observation belongs to a different pipeline")
        history = self._history.setdefault(observation.source_id, _SourceHistory())
        existing = history.observations.get(observation.window_start)
        history.observations[observation.window_start] = (
            observation if existing is None else existing.merge(observation)
        )

    # -- evaluation --------------------------------------------------------
    def evaluate(self, *, now: datetime | None = None) -> EvaluationResult:
        """Recompute all sources and apply incident deduplication/recovery."""
        moment = now or _utcnow()
        analyses: list[SourceSeriesAnalysis] = []
        new: list[DiscrepancyIncident] = []
        updated: list[DiscrepancyIncident] = []
        recovered: list[DiscrepancyIncident] = []
        seen_keys: set[str] = set()

        for source_id in sorted(self._history):
            analysis = analyze_series(
                self._history[source_id].observations.values(),
                self._definition,
                self._thresholds,
            )
            analyses.append(analysis)
            self._analyses[source_id] = analysis

            for finding in analysis.findings:
                seen_keys.add(finding.dedup_key)
                existing = self._open.get(finding.dedup_key)
                if finding.recovered:
                    if existing is not None:
                        closed = _close_incident(existing, finding, moment)
                        self._incidents[finding.dedup_key] = closed
                        del self._open[finding.dedup_key]
                        recovered.append(closed)
                    continue
                if existing is None:
                    incident = _open_incident(finding, moment)
                    self._incidents[finding.dedup_key] = incident
                    self._open[finding.dedup_key] = incident
                    new.append(incident)
                else:
                    refreshed = _refresh_incident(existing, finding, moment)
                    self._incidents[finding.dedup_key] = refreshed
                    self._open[finding.dedup_key] = refreshed
                    if refreshed.revision != existing.revision or (
                        refreshed.recovery_status != existing.recovery_status
                    ):
                        updated.append(refreshed)

        # Open incidents with no current finding: telemetry became incomplete
        # or dropped below the threshold. Recovery is unproven, so keep them
        # open and say so.
        for key, incident in list(self._open.items()):
            if key in seen_keys:
                continue
            if incident.recovery_status == "unverified":
                continue
            marked = DiscrepancyIncident(
                **{
                    **incident.__dict__,
                    "recovery_status": "unverified",
                    "revision": incident.revision + 1,
                }
            )
            self._open[key] = marked
            self._incidents[key] = marked
            updated.append(marked)

        return EvaluationResult(
            analyses=tuple(analyses),
            new_incidents=tuple(new),
            updated_incidents=tuple(updated),
            recovered_incidents=tuple(recovered),
            open_incidents=tuple(self._open.values()),
        )

    # -- reads -------------------------------------------------------------
    def list_incidents(self) -> tuple[DiscrepancyIncident, ...]:
        return tuple(
            sorted(self._incidents.values(), key=lambda item: item.detected_at, reverse=True)
        )

    def open_incidents(self) -> tuple[DiscrepancyIncident, ...]:
        return tuple(self._open.values())

    def list_analyses(self) -> tuple[SourceSeriesAnalysis, ...]:
        return tuple(self._analyses[key] for key in sorted(self._analyses))

    def analysis_for(self, pipeline_id: UUID, source_id: str) -> SourceSeriesAnalysis | None:
        analysis = self._analyses.get(source_id)
        if analysis is None or analysis.pipeline_id != pipeline_id:
            return None
        return analysis


# ---------------------------------------------------------------------------
# Incident construction helpers
# ---------------------------------------------------------------------------


def _open_incident(finding: DiscrepancyFinding, moment: datetime) -> DiscrepancyIncident:
    return DiscrepancyIncident(
        id=uuid4(),
        dedup_key=finding.dedup_key,
        pipeline_id=finding.pipeline_id,
        source_id=finding.source_id,
        from_stage=finding.from_stage,
        to_stage=finding.to_stage,
        first_discrepancy_stage=finding.first_discrepancy_stage,
        state=finding.state,
        priority=finding.priority,
        status="open",
        detected_at=moment,
        last_seen_at=moment,
        recovered_at=None,
        occurrence_count=finding.window_count,
        peak_discrepancy_pct=finding.peak_discrepancy_pct,
        missing_total=finding.missing_total,
        expected_total=finding.expected_total,
        persistent=finding.persistent,
        sudden=finding.sudden,
        location_certain=finding.location_certain,
        confidence=finding.confidence,
        recovery_status=finding.recovery_status,
        evidence=finding.evidence,
        revision=1,
    )


def _refresh_incident(
    existing: DiscrepancyIncident, finding: DiscrepancyFinding, moment: datetime
) -> DiscrepancyIncident:
    priority = existing.priority
    if PRIORITY_RANK[finding.priority] > PRIORITY_RANK[priority]:
        priority = finding.priority
    state = "confirmed" if "confirmed" in (existing.state, finding.state) else "suspected"
    return DiscrepancyIncident(
        id=existing.id,
        dedup_key=existing.dedup_key,
        pipeline_id=existing.pipeline_id,
        source_id=existing.source_id,
        from_stage=existing.from_stage,
        to_stage=existing.to_stage,
        first_discrepancy_stage=finding.first_discrepancy_stage,
        state=state,  # type: ignore[arg-type]
        priority=priority,
        status="open",
        detected_at=existing.detected_at,
        last_seen_at=moment,
        recovered_at=None,
        occurrence_count=max(existing.occurrence_count, finding.window_count),
        peak_discrepancy_pct=max(existing.peak_discrepancy_pct, finding.peak_discrepancy_pct),
        missing_total=max(existing.missing_total, finding.missing_total),
        expected_total=finding.expected_total,
        persistent=existing.persistent or finding.persistent,
        sudden=existing.sudden or finding.sudden,
        location_certain=finding.location_certain,
        confidence=max(existing.confidence, finding.confidence),
        recovery_status=finding.recovery_status,
        evidence=finding.evidence or existing.evidence,
        revision=existing.revision + 1,
    )


def _close_incident(
    existing: DiscrepancyIncident, finding: DiscrepancyFinding, moment: datetime
) -> DiscrepancyIncident:
    return DiscrepancyIncident(
        **{
            **existing.__dict__,
            "status": "recovered",
            "recovered_at": finding.recovered_at or moment,
            "last_seen_at": moment,
            "recovery_status": "recovered",
            "state": "confirmed" if "confirmed" in (existing.state, finding.state) else "suspected",
            "evidence": tuple(finding.evidence) or existing.evidence,
            "revision": existing.revision + 1,
        }
    )
