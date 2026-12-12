"""Log disappearance and pipeline discrepancy detection (CP-14).

Monitors source activity across telemetry batches to detect:
1. Expected source becomes silent (no batches/events for > silence_threshold_minutes).
2. Sudden unexpected drop in log volume (recent rate vs baseline rate).
3. Intermittent log delivery (frequent gaps in activity).
4. Recovery when log delivery resumes (reopens/resolves open outage incidents).

Maintains state across batch ingestions using database persistence (or inspection
of historical telemetry batches) to avoid false positives and duplicate incidents.

Each detection owns one evidence type and one dedup rule: at most one *open*
incident per (pipeline, source, evidence type). A condition is only closed when
that same condition is observed as resolved, so a volume drop is not closed by
the next batch while the volume is still low.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logguard.detection.thresholds import DetectionThresholds
from app.logguard.models.detection import DetectionEvidence
from app.logguard.models.incident import Incident
from app.logguard.models.telemetry import TelemetryBatch
from app.logguard.storage.models import (
    DetectionEvidenceRow,
    IncidentRow,
    TelemetryBatchRow,
    TelemetryEventRow,
)

SILENCE = "source_silence"
VOLUME_DROP = "volume_drop"
INTERMITTENT = "intermittent_delivery"
RECOVERY = "source_recovery"
DISAPPEARANCE_TYPES = (SILENCE, VOLUME_DROP, INTERMITTENT)


def _now() -> datetime:
    return datetime.now(UTC)


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _gaps_minutes(records: list[dict[str, Any]]) -> list[float]:
    """Minutes between consecutive batches, oldest first."""
    return [
        (curr["ingestion_time"] - prev["ingestion_time"]).total_seconds() / 60.0
        for prev, curr in zip(records, records[1:], strict=False)
    ]


def _volume_comparison(
    records: list[dict[str, Any]],
    now: datetime,
    thresholds: DetectionThresholds,
) -> tuple[float, float, float] | None:
    """Return (baseline_avg, recent_avg, drop_ratio) or None if not measurable."""
    recent_cutoff = thresholds.recent_window_minutes * 60
    recent = [r for r in records if (now - r["ingestion_time"]).total_seconds() <= recent_cutoff]
    baseline = [r for r in records if (now - r["ingestion_time"]).total_seconds() > recent_cutoff]
    if not recent or not baseline:
        return None
    avg_baseline = sum(r["count"] for r in baseline) / len(baseline)
    avg_recent = sum(r["count"] for r in recent) / len(recent)
    if avg_baseline < thresholds.min_baseline_events:
        return None
    drop_ratio = (avg_baseline - avg_recent) / avg_baseline
    return avg_baseline, avg_recent, drop_ratio


def _is_intermittent_gap(gap: float, thresholds: DetectionThresholds) -> bool:
    """A gap long enough to be irregular but too short to be silence."""
    return thresholds.intermittent_min_gap_minutes <= gap < thresholds.silence_threshold_minutes


def _evidence(
    incident_id: UUID,
    evidence_type: str,
    description: str,
    metrics: dict[str, Any],
    timestamp: datetime,
) -> DetectionEvidence:
    return DetectionEvidence(
        id=uuid4(),
        incident_id=incident_id,
        type=evidence_type,  # type: ignore[arg-type]
        description=description,
        metrics=metrics,
        timestamp=timestamp,
    )


def _new_incident(
    session: Session,
    current_batch: TelemetryBatch,
    pipeline_id: UUID,
    priority: str,
    evidence: DetectionEvidence,
    now: datetime,
) -> Incident:
    incident = Incident(
        id=evidence.incident_id,
        pipeline_id=pipeline_id,
        batch_id=current_batch.batch_id,
        detected_at=now,
        status="open",
        priority=priority,  # type: ignore[arg-type]
        evidence=[evidence],
        created_by="system:disappearance-detector",
    )
    from app.logguard.storage.repository import StorageRepository

    StorageRepository(session).save_incident(incident)
    return incident


def _open_incidents_for_source(
    session: Session, pipeline_id: UUID, source_id: str
) -> list[IncidentRow]:
    """Open disappearance incidents of one source (evaluated per evidence type)."""
    rows = session.scalars(
        select(IncidentRow)
        .join(IncidentRow.evidence)
        .where(
            IncidentRow.pipeline_id == pipeline_id.hex,
            IncidentRow.status == "open",
        )
    ).all()
    matched: dict[str, IncidentRow] = {}
    for row in rows:
        for ev in row.evidence:
            metrics = ev.metrics or {}
            if metrics.get("source_id") == source_id and ev.type in DISAPPEARANCE_TYPES:
                # Latest incident wins if two of the same type are open.
                matched[ev.type] = row
    return list(matched.values())


def evaluate_source_disappearance(
    session: Session,
    current_batch: TelemetryBatch,
    pipeline_id: UUID,
    thresholds: DetectionThresholds,
) -> list[Incident]:
    """Evaluate source activity and disappearance against historical telemetry.

    Called synchronously on every batch ingestion.
    Returns any newly created Incident objects (recovery is applied in place).
    """
    now = _to_utc(current_batch.ingestion_time)
    source_id = current_batch.source_id
    source_name = current_batch.source

    # Fetch recent batches for this source within baseline window
    baseline_cutoff = now - timedelta(minutes=thresholds.baseline_window_minutes)
    rows = session.scalars(
        select(TelemetryBatchRow)
        .where(
            TelemetryBatchRow.source_id == source_id,
            TelemetryBatchRow.ingestion_time >= baseline_cutoff.replace(tzinfo=None),
        )
        .order_by(TelemetryBatchRow.ingestion_time.asc())
    ).all()

    if not rows:
        return []

    # Calculate event counts per batch
    batch_records: list[dict[str, Any]] = []
    for r in rows:
        ev_count = (
            len(r.events)
            if r.events
            else session.query(TelemetryEventRow).filter_by(batch_id=r.id).count()
        )
        batch_records.append(
            {
                "batch_id": r.id,
                "ingestion_time": _to_utc(r.ingestion_time),
                "count": ev_count,
            }
        )

    gaps = _gaps_minutes(batch_records)
    last_gap = gaps[-1] if gaps else None
    volume = _volume_comparison(batch_records, now, thresholds)
    needed_gaps = thresholds.intermittent_min_gaps
    tail_gaps = gaps[-needed_gaps:] if len(gaps) >= needed_gaps else []

    # Condition per evidence type. `None` means "not measurable this batch":
    # an unmeasurable condition never opens or closes an incident.
    silence_active = (
        None if last_gap is None else last_gap >= thresholds.silence_threshold_minutes
    )
    volume_active = None if volume is None else volume[2] >= thresholds.volume_drop_threshold_pct
    # Intermittent delivery: the last N gaps are all irregular. Delivery that
    # returns to a normal cadence drops them out of the tail and recovers.
    intermittent_active = bool(tail_gaps) and all(
        _is_intermittent_gap(gap, thresholds) for gap in tail_gaps
    )

    open_incidents = _open_incidents_for_source(session, pipeline_id, source_id)
    open_by_type: dict[str, IncidentRow] = {}
    for row in open_incidents:
        for ev in row.evidence:
            metrics = ev.metrics or {}
            if metrics.get("source_id") == source_id and ev.type in DISAPPEARANCE_TYPES:
                open_by_type[ev.type] = row

    incidents_to_return: list[Incident] = []

    # --- Recovery: close only when the same condition is observed resolved ---
    resolved = {
        SILENCE: silence_active is False,
        VOLUME_DROP: volume_active is False,
        # Recovery needs fresh traffic: normal cadence replaces the irregular
        # gaps in the tail, so the incident closes.
        INTERMITTENT: not intermittent_active,
    }
    for evidence_type, row in list(open_by_type.items()):
        if not resolved.get(evidence_type, False):
            continue
        recovery_metrics: dict[str, Any] = {
            "source_id": source_id,
            "source_name": source_name,
            "resumed_at": now.isoformat(),
            "resolved_type": evidence_type,
        }
        if evidence_type == VOLUME_DROP and volume is not None:
            recovery_metrics.update(
                {
                    "baseline_avg": round(volume[0], 1),
                    "recent_avg": round(volume[1], 1),
                    "drop_pct": round(volume[2] * 100, 1),
                }
            )
        row.status = "closed"
        session.add(
            DetectionEvidenceRow(
                id=uuid4().hex,
                incident_id=row.id,
                type=RECOVERY,
                description=(
                    f"Log delivery recovered for source '{source_name}' ({source_id}); "
                    f"{evidence_type} condition resolved."
                ),
                metrics=recovery_metrics,
                timestamp=now.replace(tzinfo=None),
            )
        )
        session.flush()
        open_by_type.pop(evidence_type, None)

    # --- Detection: one open incident per (source, evidence type) -----------
    if silence_active and SILENCE not in open_by_type:
        gap = last_gap if last_gap is not None else 0.0
        evidence = _evidence(
            uuid4(),
            SILENCE,
            (
                f"Source '{source_name}' ({source_id}) was silent for {gap:.1f} minutes "
                f"(threshold {thresholds.silence_threshold_minutes}m)."
            ),
            {
                "source_id": source_id,
                "source_name": source_name,
                "last_seen": batch_records[-2]["ingestion_time"].isoformat()
                if len(batch_records) >= 2
                else None,
                "silence_duration_minutes": round(gap, 1),
                "threshold_minutes": thresholds.silence_threshold_minutes,
            },
            now,
        )
        incidents_to_return.append(
            _new_incident(session, current_batch, pipeline_id, "high", evidence, now)
        )

    if volume_active and VOLUME_DROP not in open_by_type and volume is not None:
        avg_baseline, avg_recent, drop_ratio = volume
        evidence = _evidence(
            uuid4(),
            VOLUME_DROP,
            (
                f"Sudden volume drop detected for source '{source_name}' ({source_id}): "
                f"recent avg {avg_recent:.1f} events vs baseline {avg_baseline:.1f} "
                f"({drop_ratio * 100:.1f}% drop)."
            ),
            {
                "source_id": source_id,
                "source_name": source_name,
                "baseline_avg": round(avg_baseline, 1),
                "recent_avg": round(avg_recent, 1),
                "drop_pct": round(drop_ratio * 100, 1),
                "threshold_pct": thresholds.volume_drop_threshold_pct * 100,
            },
            now,
        )
        incidents_to_return.append(
            _new_incident(session, current_batch, pipeline_id, "medium", evidence, now)
        )

    if intermittent_active and INTERMITTENT not in open_by_type:
        evidence = _evidence(
            uuid4(),
            INTERMITTENT,
            (
                f"Intermittent delivery detected for source '{source_name}' ({source_id}): "
                f"{len(tail_gaps)} consecutive gaps of at least "
                f"{thresholds.intermittent_min_gap_minutes}m."
            ),
            {
                "source_id": source_id,
                "source_name": source_name,
                "gap_count": len(tail_gaps),
                "max_gap_minutes": round(max(tail_gaps), 1),
                "min_gap_minutes": thresholds.intermittent_min_gap_minutes,
                "threshold_gaps": thresholds.intermittent_min_gaps,
                "window_minutes": thresholds.baseline_window_minutes,
            },
            now,
        )
        incidents_to_return.append(
            _new_incident(session, current_batch, pipeline_id, "medium", evidence, now)
        )

    return incidents_to_return
