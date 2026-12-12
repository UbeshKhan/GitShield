"""Adaptation AI integration interface for CP-16 Root-Cause Analysis.

This module defines the clean interface between GitShield's RCA engine and
the Adaptation AI model (being developed by the teammate). The interface
is designed to:

1. Allow the RCA engine to call the Adaptation AI model when available.
2. Fall back to the deterministic AI explainer (Groq + fallback) when the
   Adaptation AI model is not yet available.
3. Not block the CP-16 milestone — the interface is a contract, not the
   implementation.

The Adaptation AI model will be integrated via the `AdaptationAIProvider`
protocol. When the teammate's model is ready, it can be registered as the
active provider and the RCA engine will use it automatically.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Literal, Optional
from uuid import UUID

logger = logging.getLogger(__name__)


class RootCauseInput(ABC):
    """Interface for the structured input to the Adaptation AI model."""

    incident_id: UUID
    pipeline_id: UUID
    batch_id: UUID
    detected_at: datetime
    status: str
    priority: str
    evidence: list[dict[str, Any]]
    pipeline_name: str
    pipeline_stages: list[str]


class RootCauseOutput(ABC):
    """Interface for the structured output from the Adaptation AI model."""

    category: str
    confidence: str  # "confirmed" | "likely" | "suspected" | "unknown"
    title: str
    body: str
    affected_stages: list[str]
    timeline: list[dict[str, str]]
    recommended_actions: list[str]
    evidence_summary: dict[str, int]
    source: Literal["adaptation_ai", "ai", "fallback"]
    created_at: datetime


class AdaptationAIProvider(ABC):
    """Abstract provider for the Adaptation AI model.

    When the teammate's Adaptation AI model is ready, implement this
    protocol and register it via `set_active_provider()`. The RCA engine
    will check for an active provider before falling back to the Groq
    explainer.
    """

    @abstractmethod
    def analyze(
        self,
        incident_id: UUID,
        pipeline_id: UUID,
        batch_id: UUID,
        detected_at: datetime,
        status: str,
        priority: str,
        evidence: list[dict[str, Any]],
        pipeline_name: str,
        pipeline_stages: list[str],
    ) -> dict[str, Any]:
        """Run the Adaptation AI model to produce a root-cause analysis.

        Returns a dict matching the `RootCauseOutput` interface:
        {
            "category": str,
            "confidence": str,
            "title": str,
            "body": str,
            "affected_stages": list[str],
            "timeline": list[dict[str, str]],
            "recommended_actions": list[str],
            "evidence_summary": dict[str, int],
            "source": "adaptation_ai",
            "created_at": datetime,
        }

        Must not raise — return a fallback dict on failure.
        """
        ...


# Global provider registry
_active_provider: Optional[AdaptationAIProvider] = None


def set_active_provider(provider: AdaptationAIProvider) -> None:
    """Register the active Adaptation AI provider.

    Call this once the teammate's model is ready. The RCA engine will
    use it preferentially over the Groq explainer.
    """
    global _active_provider
    _active_provider = provider
    logger.info("Adaptation AI provider registered: %s", type(provider).__name__)


def get_active_provider() -> Optional[AdaptationAIProvider]:
    """Return the currently registered Adaptation AI provider, or None."""
    return _active_provider


def try_adaptation_ai(
    incident_id: UUID,
    pipeline_id: UUID,
    batch_id: UUID,
    detected_at: datetime,
    status: str,
    priority: str,
    evidence: list[dict[str, Any]],
    pipeline_name: str,
    pipeline_stages: list[str],
) -> Optional[dict[str, Any]]:
    """Attempt to run the Adaptation AI model if one is registered.

    Returns the analysis dict if a provider is available and succeeds,
    or None if no provider is registered (caller should fall back to
    the Groq explainer).
    """
    provider = get_active_provider()
    if provider is None:
        return None

    try:
        result = provider.analyze(
            incident_id=incident_id,
            pipeline_id=pipeline_id,
            batch_id=batch_id,
            detected_at=detected_at,
            status=status,
            priority=priority,
            evidence=evidence,
            pipeline_name=pipeline_name,
            pipeline_stages=pipeline_stages,
        )
        # Validate required fields
        required = {"category", "confidence", "title", "body"}
        if not required.issubset(result.keys()):
            logger.warning(
                "Adaptation AI output missing required fields: %s; falling back",
                required - set(result.keys()),
            )
            return None

        result.setdefault("affected_stages", [])
        result.setdefault("timeline", [])
        result.setdefault("recommended_actions", [])
        result.setdefault("evidence_summary", {})
        result["source"] = "adaptation_ai"
        result["created_at"] = result.get("created_at", datetime.now(timezone.utc))
        return result

    except Exception as exc:
        logger.warning(
            "Adaptation AI provider failed (%s); falling back to Groq explainer",
            exc.__class__.__name__,
        )
        return None
