"""Security hardening (Person 3) — blueprint §6.

Two concerns, both evidence-based and **pure / additive**:

1. **Secret handling** — `redact_secrets` + `SecretRedactionFilter` keep API
   keys / tokens / bearer secrets out of logs (blueprint §6 "Secrets never
   logged. Use a logging.Filter to redact").

2. **Security-informed prioritization** — `assess_security_risk` attaches a
   rationale to an incident's priority based on *pipeline stage criticality*
   (unexplained permanent loss at core storage/transmission stages is the
   highest-severity case, blueprint §6). It does **not** mutate the
   deterministic detection-engine severity (matrix §2.4); it is a post-step
   the AI/dashboard/queueing layer can consume.

> Domain boundary (blueprint §6 "Do not merge these domains"): exploitability
> and reachability evidence belong to GitShield's code-vulnerability domain
> (CVSS, dependency vulns). LogGuard has **no** such evidence type — its
> evidence taxonomy is the 10 frozen telemetry types (matrix §1.6). Security
> prioritization here therefore operates on stage criticality, never on
> invented vulnerability/exploitability/reachability evidence.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Sequence

# Core pipeline stages whose permanent loss is highest-impact (blueprint §6).
CORE_STAGES: frozenset[str] = frozenset({"storage", "transmitter"})

# Evidence types that represent unexplained *permanent* loss (matrix §2.4 row 1).
LOSS_TYPES: frozenset[str] = frozenset(
    {
        "collection_loss",
        "transmission_loss",
        "processing_loss",
        "multi_stage_loss",
    }
)

_PRIORITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}

# Secret shapes to redact from log output. Deliberately avoids bare UUIDs/hex
# so batch/incident ids in logs are not clobbered.
_SECRET_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"(?i)\b(api[_-]?key|apikey|secret|token)\b\s*[:=]\s*[\S]+"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*"),
    re.compile(r"(?i)\b(sk|gsk)[_-][A-Za-z0-9]{8,}\b"),
]


def redact_secrets(text: str) -> str:
    """Replace secret-looking substrings with ``***`` (blueprint §6)."""
    if not text:
        return text
    result = text
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub(r"\1=***" if "api" in pattern.pattern.lower() else "***", result)
    return result


class SecretRedactionFilter(logging.Filter):
    """``logging.Filter`` that redacts secrets from record messages/args."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_secrets(str(record.msg))
        if record.args:
            if isinstance(record.args, dict):
                record.args = {k: redact_secrets(str(v)) for k, v in record.args.items()}
            elif isinstance(record.args, tuple):
                record.args = tuple(redact_secrets(str(a)) for a in record.args)
            else:
                record.args = redact_secrets(str(record.args))
        return True


def _loss_stages(evidence: Any) -> list[str]:
    """All pipeline stages implicated by a loss-type evidence item.

    Multi-stage loss names every lossy stage via ``metrics.detected_stages``;
    single-loss types carry a scalar ``metrics.stage``.
    """
    if isinstance(evidence, dict):
        metrics = evidence.get("metrics") or {}
        etype = evidence.get("type")
    else:
        metrics = getattr(evidence, "metrics", None) or {}
        etype = getattr(evidence, "type", None)
    if etype not in LOSS_TYPES:
        return []
    detected = metrics.get("detected_stages")
    if isinstance(detected, (list, tuple)) and detected:
        return [str(s) for s in detected]
    stage = metrics.get("stage")
    return [str(stage)] if stage is not None else []


@dataclass
class SecurityAssessment:
    """Additive security view over a deterministic incident priority."""

    base_priority: str
    effective_priority: str
    escalated: bool
    core_stages_involved: list[str]
    rationale: str


def assess_security_risk(
    priority: str,
    evidence: Sequence[Any],
) -> SecurityAssessment:
    """Evidence-based security prioritization (blueprint §6).

    Escalates to ``critical`` when unexplained permanent loss occurs at a
    core storage/transmission stage and the base priority is already
    high/critical. Never lowers a priority and never rewrites the detection
    engine's frozen severity — it only adds a rationale for the AI/dashboard
    layer to surface.
    """
    involved: list[str] = sorted(
        {
            stage
            for ev in evidence
            for stage in _loss_stages(ev)
            if stage in CORE_STAGES
        }
    )

    if not involved:
        return SecurityAssessment(
            base_priority=priority,
            effective_priority=priority,
            escalated=False,
            core_stages_involved=[],
            rationale="No permanent loss at a core storage/transmission stage; "
            "detection priority retained.",
        )

    if _PRIORITY_RANK.get(priority, 0) >= _PRIORITY_RANK["high"]:
        return SecurityAssessment(
            base_priority=priority,
            effective_priority="critical",
            escalated=priority != "critical",
            core_stages_involved=involved,
            rationale=(
                "Unexplained permanent loss at core stage(s) "
                f"{', '.join(involved)}; escalated to critical "
                f"(base {priority}) per blueprint §6 stage-criticality rule."
            ),
        )

    return SecurityAssessment(
        base_priority=priority,
        effective_priority=priority,
        escalated=False,
        core_stages_involved=involved,
        rationale=(
            f"Loss at core stage(s) {', '.join(involved)} below escalation bar; "
            f"base priority {priority} retained and flagged for review."
        ),
    )
