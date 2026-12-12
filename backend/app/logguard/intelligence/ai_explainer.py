"""AI explainer (Person 3) — blueprint §5.

Generates a `RootCauseExplanation` for an incident by calling Groq on the
structured detection evidence, with a **deterministic fallback** when the
provider is unavailable (missing key, timeout, API error, or malformed
output). The explainer never raises into the caller: incident creation and
the explain endpoint stay unaffected by AI outages (matrix §4.2 row 8).

Contract (blueprint §5):
- Input  = `{incident_id, evidence[{type, metrics}], pipeline{name, stages}}`.
- Output = `{title, body, confidence (0.0-1.0), references[]}`.
- The AI reasons **only** from the provided evidence — it never invents
  counts, stages, or claims.
- No evidence -> body "No anomalies detected.".
- Groq failure -> deterministic fallback, confidence `0.5`.
- Rate limit: 5 prompts/min (enforced at the explainer, matrix A22).

Prompt injection (blueprint §6): prompts are built from the *structured,
frozen* evidence payload (evidence `type` is a fixed Literal, `metrics` are
our own counters, pipeline stage names). No free-form user text is ever
injected verbatim into the prompt.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Sequence

from pydantic import BaseModel, Field

from app.logguard.api.dependencies import AI_PROMPTS_PER_MIN, ai_rate_limiter
from app.logguard.config import get_settings

logger = logging.getLogger(__name__)

# Hard cap on a single Groq call so a hung provider falls back promptly
# instead of stalling the explain endpoint.
GROQ_TIMEOUT_SECONDS = 30.0

# Canonical evidence unit. Any object/row exposing `.type`, `.metrics`,
# `.description` (e.g. `app.models.detection.DetectionEvidence` or a storage
# `DetectionEvidenceRow`) is normalized to this shape before use.
EvidenceUnit = dict[str, Any]


class AIExplanationOutput(BaseModel):
    """Strict output contract for the Groq explainer (blueprint §5)."""

    title: str = Field(min_length=1)
    body: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    references: list[str] = Field(default_factory=list)


@dataclass
class ExplanationResult:
    """The explanation to store, plus which path produced it."""

    title: str
    body: str
    confidence: float
    references: list[str] = field(default_factory=list)
    source: str = "fallback"  # "ai" | "fallback"


def normalize_evidence(evidence: Sequence[Any]) -> list[EvidenceUnit]:
    """Normalize model/row evidence objects to the plain dict contract."""
    units: list[EvidenceUnit] = []
    for ev in evidence:
        if isinstance(ev, dict):
            units.append(
                {
                    "type": ev.get("type"),
                    "metrics": ev.get("metrics") or {},
                    "description": ev.get("description", ""),
                }
            )
        else:
            units.append(
                {
                    "type": getattr(ev, "type", None),
                    "metrics": getattr(ev, "metrics", None) or {},
                    "description": getattr(ev, "description", ""),
                }
            )
    return units


def build_explainer_input(
    incident_id: Any,
    evidence: Sequence[Any],
    pipeline: dict[str, Any],
) -> dict[str, Any]:
    """Build the exact blueprint §5 input payload (structured, no raw text)."""
    return {
        "incident_id": str(incident_id),
        "evidence": [
            {"type": u["type"], "metrics": u["metrics"]}
            for u in normalize_evidence(evidence)
        ],
        "pipeline": {
            "name": pipeline.get("name", ""),
            "stages": list(pipeline.get("stages", [])),
        },
    }


def build_prompt(payload: dict[str, Any]) -> str:
    """Fixed prompt template + compact JSON payload. No verbatim user input."""
    return (
        "You are LogGuard's telemetry root-cause analyzer. Reason ONLY from the "
        "structured evidence below; never invent counts, stages, or claims. "
        "Respond with a single JSON object with keys: title (string), body "
        "(string), confidence (float 0.0-1.0), references (list of strings). "
        "If no anomaly is present, set body to 'No anomalies detected.' and "
        "confidence to 0.5.\n"
        "EVIDENCE:\n" + json.dumps(payload, separators=(",", ":"))
    )


def fallback_explanation(evidence: Sequence[Any]) -> ExplanationResult:
    """Deterministic, evidence-based fallback (blueprint §5; confidence 0.5).

    Reasons only from stored evidence — it never fabricates counts. With no
    evidence it returns the generic 'No anomalies detected.' body.
    """
    units = normalize_evidence(evidence)
    if not units:
        return ExplanationResult(
            title="No anomalies detected",
            body="No anomalies detected.",
            confidence=0.5,
            references=[],
            source="fallback",
        )
    first = units[0]
    return ExplanationResult(
        title="Possible pipeline disruption",
        body=first.get("description") or "Pipeline telemetry anomaly detected.",
        confidence=0.5,
        references=[],
        source="fallback",
    )


def _call_groq(prompt: str, *, api_key: str, model: str, timeout: float) -> str:
    """Invoke Groq (sync client). Imported lazily so the module has no hard
    dependency at import time and tests can stub this seam cleanly.

    The ``groq`` package is optional in the integrated GitShield deployment:
    when it is not installed the ImportError propagates to the caller, which
    falls back to the deterministic explanation (confidence 0.5). This keeps
    the explainer functional with zero extra dependencies — the same
    degradation GitShield's own LLM layer performs with its mock provider.
    """
    from groq import Groq  # type: ignore[import-not-found]

    client = Groq(api_key=api_key, timeout=timeout)
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
    )
    return response.choices[0].message.content or ""


def _parse_ai_output(raw: str) -> AIExplanationOutput:
    """Parse and validate the model's JSON output against the strict contract."""
    text = raw.strip()
    if text.startswith("```"):  # tolerate fenced code blocks
        text = text.strip("`").strip()
    return AIExplanationOutput.model_validate_json(text)


def explain_incident(
    *,
    incident_id: Any,
    evidence: Sequence[Any],
    pipeline: dict[str, Any],
    client_ip: str = "internal",
) -> ExplanationResult:
    """Produce an explanation for an incident: live AI, else fallback.

    Never raises. Falls back to the deterministic explanation when the Groq
    key is unset, the 5 prompts/min limiter is exceeded, the call times out or
    errors, or the output fails to validate.
    """
    settings = get_settings()
    api_key = (settings.groq_api_key or "").strip()

    units = normalize_evidence(evidence)
    if not api_key:
        logger.info("Groq API key not configured; using deterministic fallback")
        return fallback_explanation(units)

    if not ai_rate_limiter.try_check(client_ip, "AI", AI_PROMPTS_PER_MIN):
        retry_after = ai_rate_limiter.seconds_until_allowed(client_ip, "AI")
        logger.warning(
            "AI prompt rate limit exceeded; using deterministic fallback (retry in %ss)",
            retry_after,
        )
        return fallback_explanation(units)

    payload = build_explainer_input(incident_id, units, pipeline)
    prompt = build_prompt(payload)
    try:
        raw = _call_groq(
            prompt,
            api_key=api_key,
            model=settings.groq_model,
            timeout=GROQ_TIMEOUT_SECONDS,
        )
        output = _parse_ai_output(raw)
        return ExplanationResult(
            title=output.title,
            body=output.body,
            confidence=output.confidence,
            references=list(output.references),
            source="ai",
        )
    except Exception as exc:  # noqa: BLE001 - provider/parse failures -> fallback
        logger.warning(
            "Groq explanation failed (%s); using deterministic fallback",
            exc.__class__.__name__,
        )
        return fallback_explanation(units)
