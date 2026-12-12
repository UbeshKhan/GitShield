"""Intelligence package (Person 3).

Phase 4 home for the Groq explainer (blueprint §5) and the security layer
(blueprint §6). `ai_explainer` produces a live AI explanation with a
deterministic fallback on provider failure; `security` provides secret
redaction and evidence-based security-informed prioritization (stage
criticality). The explainer never raises — AI outages cannot break incident
creation or the explain endpoint.
"""
from app.logguard.intelligence.ai_explainer import (
    AIExplanationOutput,
    ExplanationResult,
    explain_incident,
)
from app.logguard.intelligence.security import SecurityAssessment, assess_security_risk, redact_secrets

__all__ = [
    "AIExplanationOutput",
    "ExplanationResult",
    "SecurityAssessment",
    "assess_security_risk",
    "explain_incident",
    "redact_secrets",
]
