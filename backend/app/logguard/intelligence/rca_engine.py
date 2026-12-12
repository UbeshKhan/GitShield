"""Root-cause analysis (RCA) engine for log disappearance and pipeline discrepancies (CP-16).

Aggregates CP-14 (disappearance) and CP-15 (discrepancy) evidence to provide
a structured root-cause analysis for log-security incidents.

Uses the existing AI provider infrastructure (Groq + deterministic fallback)
to synthesize a grounding explanation from structured incident evidence.

Evidence categories:
- application_silence: source_silence evidence
- pipeline_congestion: volume_drop evidence
- data_loss: stage_count_gap evidence
- ingestion_failure: transmission_loss, dead_letter, collection_loss
- processing_loss: processing_loss, processing_delay
- storage_issue: database persistence failures
- unknown: insufficient or conflicting evidence

Confidence mapping:
- confirmed (1.0): direct evidence matching category
- likely (0.8): strong indirect evidence
- suspected (0.6): weak or partial evidence
- unknown (0.5): fallback / no clear pattern
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel

from app.logguard.intelligence.adaptation_ai import try_adaptation_ai
from app.logguard.intelligence.ai_explainer import ExplanationResult, explain_incident
from app.logguard.models.detection import DetectionEvidence
from app.logguard.models.incident import Incident
from app.logguard.storage.repository import StorageRepository

logger = logging.getLogger(__name__)

# Evidence category mappings
CategoryType = Literal[
    "application_silence",
    "pipeline_congestion",
    "data_loss",
    "ingestion_failure",
    "processing_loss",
    "storage_issue",
    "insufficient_evidence",
    "unknown",
]

ConfidenceType = Literal["confirmed", "likely", "suspected", "unknown"]


class RootCauseAnalysis(BaseModel):
    """Structured root-cause analysis output (CP-16)."""
    id: str
    incident_id: UUID
    category: CategoryType
    confidence: ConfidenceType
    title: str
    body: str
    affected_stages: list[str]
    timeline: list[dict[str, str]]
    recommended_actions: list[str]
    evidence_summary: dict[str, int]
    source: Literal["adaptation_ai", "ai", "fallback"] = "fallback"
    created_at: datetime


def analyze_incident(incident: Incident, repo: StorageRepository) -> dict[str, Any]:
    """Analyze incident evidence to produce a structured root-cause explanation.
    
    Steps:
    1. Categorize the issue based on evidence types
    2. Determine confidence level (confirmed/likely/suspected/unknown)
    3. Extract affected stages
    4. Generate timeline and recommended actions
    5. Call AI explainer for synthesis (if available)
    6. Return structured RCA output
    
    Args:
        incident: The incident to analyze
        repo: Storage repository for additional context (e.g., pipeline info)
    
    Returns:
        Structured RCA analysis dictionary
    """
    # 1. Collect and categorize evidence
    evidence_types = {e.type for e in incident.evidence}
    evidence_descriptions = {e.type: e.description for e in incident.evidence}
    evidence_metrics = {e.type: (e.metrics or {}) for e in incident.evidence}
    
    # 2. Map evidence to root-cause categories and confidence
    category = "unknown"
    confidence = "unknown"
    affected_stages = set()
    
    # Category priority (higher priority wins)
    if "source_silence" in evidence_types:
        category = "application_silence"
        confidence = "confirmed"
    elif "volume_drop" in evidence_types:
        category = "pipeline_congestion"
        confidence = "likely"
    elif "multi_stage_loss" in evidence_types:
        category = "data_loss"
        confidence = "confirmed"
    elif "transmission_loss" in evidence_types or "dead_letter" in evidence_types:
        category = "ingestion_failure"
        confidence = "confirmed"
    elif "processing_loss" in evidence_types or "processing_delay" in evidence_types:
        category = "processing_loss"
        confidence = "likely"
    elif "collection_loss" in evidence_types:
        category = "ingestion_failure"
        confidence = "suspected"

    # CP-15 "insufficient" handling: a discrepancy incident records its data
    # confidence in the frozen evidence `metrics.state` (confirmed/suspected/
    # insufficient). When any evidence is marked "insufficient" there is not
    # enough telemetry to attribute a concrete cause, so we report
    # `insufficient_evidence` instead of guessing. This reads a real field —
    # it never fabricates a cause. It must run BEFORE recommendations are
    # generated so the actions match the final category.
    cp15_states = {
        (ev.metrics or {}).get("state")
        for ev in incident.evidence
        if (ev.metrics or {}).get("state")
    }
    if "insufficient" in cp15_states:
        category = "insufficient_evidence"
        confidence = "unknown"
    
    # Extract affected stages
    for ev in incident.evidence:
        metrics = ev.metrics or {}
        if "stage" in metrics:
            affected_stages.add(metrics["stage"])
        if "stages" in metrics:
            affected_stages.update(metrics["stages"])
        if "source" in metrics:
            affected_stages.add(metrics["source"])
    
    # 3. Generate timeline from evidence timestamps
    timeline = []
    if incident.detected_at:
        timeline.append({
            "event": "incident_detected",
            "timestamp": incident.detected_at.isoformat(),
            "description": f"Incident detected for pipeline {incident.pipeline_id}",
        })
    
    for ev in incident.evidence:
        if ev.timestamp:
            timeline.append({
                "event": "evidence_observed",
                "timestamp": ev.timestamp.isoformat(),
                "description": f"Evidence {ev.type}: {ev.description}",
            })
    
    # Sort timeline by timestamp
    timeline.sort(key=lambda x: x.get("timestamp", ""))
    
    # 4. Generate recommended actions based on category
    recommended_actions = generate_recommendations(category, evidence_types, evidence_metrics)
    
    # 5. Build evidence summary
    evidence_summary = {
        type: len([e for e in incident.evidence if e.type == type])
        for type in evidence_types
    }
    
    # 6. Gather pipeline context + prepare structured evidence for the explainer
    pipeline_info = get_pipeline_info(repo, incident.pipeline_id)
    ai_evidence = [
        {"type": e.type, "metrics": e.metrics or {}, "description": e.description}
        for e in incident.evidence
    ]
    
    # 7. Call AI explainer for synthesis (if available)
    # First try the Adaptation AI provider (if registered by the teammate)
    adaptation_result = try_adaptation_ai(
        incident_id=incident.id,
        pipeline_id=incident.pipeline_id,
        batch_id=incident.batch_id,
        detected_at=incident.detected_at,
        status=incident.status,
        priority=incident.priority,
        evidence=ai_evidence,
        pipeline_name=pipeline_info.get("name", ""),
        pipeline_stages=pipeline_info.get("stages", []),
    )

    if adaptation_result is not None:
        # Adaptation AI model is available and produced a result
        rca = {
            "id": str(incident.id),
            "incident_id": str(incident.id),
            "category": adaptation_result.get("category", category),
            "confidence": adaptation_result.get("confidence", confidence),
            "title": adaptation_result.get("title", ""),
            "body": adaptation_result.get("body", ""),
            "affected_stages": adaptation_result.get("affected_stages", sorted(list(affected_stages))),
            "timeline": adaptation_result.get("timeline", timeline),
            "recommended_actions": adaptation_result.get("recommended_actions", recommended_actions),
            "evidence_summary": adaptation_result.get("evidence_summary", evidence_summary),
            "source": "adaptation_ai",
            "created_at": adaptation_result.get("created_at", datetime.now(timezone.utc)),
        }
        logger.info(
            f"RCA generated via Adaptation AI for incident {incident.id}: "
            f"category={rca['category']}, confidence={rca['confidence']}"
        )
        return rca

    # Fall back to Groq + deterministic explainer
    ai_result: ExplanationResult = explain_incident(
        incident_id=str(incident.id),
        evidence=ai_evidence,
        pipeline=pipeline_info,
    )
    
    # 7. Build RCA synthesis
    rca = {
        "id": str(incident.id),
        "incident_id": str(incident.id),
        "category": category,
        "confidence": confidence,
        "title": ai_result.title,
        "body": ai_result.body,
        "affected_stages": sorted(list(affected_stages)),
        "timeline": timeline,
        "recommended_actions": recommended_actions,
        "evidence_summary": evidence_summary,
        "source": ai_result.source,
        "created_at": datetime.now(timezone.utc),
    }
    
    logger.info(
        f"RCA generated for incident {incident.id}: "
        f"category={category}, confidence={confidence}, source={ai_result.source}"
    )
    
    return rca


def generate_recommendations(
    category: CategoryType,
    evidence_types: set[str],
    evidence_metrics: dict[str, dict[str, Any]],
) -> list[str]:
    """Generate evidence-based recommended actions based on category."""
    recommendations = []
    
    if category == "application_silence":
        recommendations.extend([
            "Verify application logging configuration is enabled",
            "Check for log rotation or log file full events",
            "Inspect application logs for silent error conditions",
            "Confirm log collection agent is running on source hosts",
        ])
    elif category == "pipeline_congestion":
        recommendations.extend([
            "Check pipeline throughput and latency metrics",
            "Review Vector buffer sizes and flush intervals",
            "Check for network saturation or bandwidth issues",
            "Evaluate load balancer configuration",
        ])
    elif category == "data_loss":
        recommendations.extend([
            "Investigate stage_count_gap in pipeline configuration",
            "Check for missing or misconfigured pipeline stages",
            "Review Vector checkpoint consistency",
            "Verify database write operations completed successfully",
        ])
    elif category == "ingestion_failure":
        recommendations.extend([
            "Verify Vector agent is running and healthy",
            "Check Vector configuration for endpoint connectivity",
            "Review dead letter queue contents if present",
            "Inspect network connectivity to Vector endpoint",
        ])
    elif category == "processing_loss":
        recommendations.extend([
            "Check processing pipeline job health and retries",
            "Review processing throughput and error rates",
            "Inspect for processing timeouts or backpressure",
            "Verify downstream system availability",
        ])
    elif category == "storage_issue":
        recommendations.extend([
            "Check database storage capacity and performance",
            "Verify database connection pool settings",
            "Review database transaction logs",
            "Inspect for storage I/O bottlenecks",
        ])
    elif category == "insufficient_evidence":
        recommendations.extend([
            "No concrete root cause: telemetry is insufficient to attribute a loss",
            "Verify all pipeline stages are emitting and ingesting data",
            "Check Vector checkpoint and buffer health for dropped batches",
            "Increase telemetry sampling or wait for more batches before re-evaluating",
        ])
    else:  # unknown
        recommendations.extend([
            "Review all evidence types for patterns",
            "Check pipeline configuration and stages",
            "Verify Vector and ingestion configuration",
            "Monitor for recurrence of the incident",
        ])
    
    # Add evidence-specific recommendations
    if "volume_drop" in evidence_types:
        recommendations.extend([
            "Identify the exact point of volume drop in the pipeline",
            "Compare before/after metrics for affected stages",
        ])
    
    if "intermittent_delivery" in evidence_types:
        recommendations.extend([
            "Investigate intermittent network connectivity",
            "Review retry logic and backoff strategies",
        ])
    
    return recommendations[:6]  # Limit to top 6 recommendations


def get_pipeline_info(repo: StorageRepository, pipeline_id: UUID) -> dict[str, Any]:
    """Retrieve pipeline information from storage repository."""
    # Try to get pipeline from repository
    try:
        pipeline = repo.get_pipeline(pipeline_id)
        if pipeline:
            return {
                "name": pipeline.name,
                "stages": [stage.name for stage in pipeline.stages] if hasattr(pipeline, "stages") else [],
            }
    except Exception as exc:
        logger.warning(f"Failed to get pipeline info: {exc}")
    
    # Return default info
    return {
        "name": f"Pipeline {pipeline_id}",
        "stages": ["ingestion", "processing", "storage"],
    }
