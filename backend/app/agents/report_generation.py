"""Report generation agent.

Consolidates findings from all agents, removes duplicates, prioritizes, and
produces a final report with a summary and actionable recommendations.
"""

from __future__ import annotations

import logging

from ..models import Finding, RepoMeta
from .base import Agent, AgentResult, _Fallback

logger = logging.getLogger(__name__)

_INSTRUCTIONS = """You are producing the final GitShield report narrative.
Return JSON: {"summary_text": str, "recommendations": [str]}

Rules:
- summary_text is 2-4 short paragraphs for an engineering audience.
- recommendations is a prioritized list (most important first) of concrete,
  actionable items, each <= 40 words.
- Reference specific findings by their titles, not invented details.
"""


class ReportGenerationAgent(Agent):
    """Produces the final consolidated report."""

    name = "report_generation"

    def run(
        self,
        findings: list[Finding],
        repo: RepoMeta,
        provider_name: str = "mock",
    ) -> AgentResult:
        """Return an AgentResult whose ``raw`` is a dict with
        ``summary_text`` and ``recommendations``."""
        result = AgentResult(agent=self.name)
        result.findings = findings  # attach the consolidated findings

        if self.provider.is_mock:
            # Delegate to the deterministic report builder.
            from ..services.report_service import build_report_from_finding_dicts

            report_obj = build_report_from_finding_dicts(
                repository=repo.full_name,
                branch=repo.branch,
                raw_findings=[f.model_dump(mode="json") for f in findings],
                ai_provider=provider_name,
            )
            result.raw = report_obj
            _Fallback().mark(result, "mock provider -> deterministic report builder")
            return result

        # Ask the LLM to write narrative + recommendations over the findings.
        r = self._ask(
            "report",
            {
                "repo": {"owner": repo.owner, "name": repo.name, "branch": repo.branch},
                "findings": [f.model_dump(mode="json") for f in findings[:200]],
            },
            _INSTRUCTIONS,
            max_tokens=2048,
        )
        if r is None:
            from ..services.report_service import build_report_from_finding_dicts

            rep = build_report_from_finding_dicts(
                repository=repo.full_name,
                branch=repo.branch,
                raw_findings=[f.model_dump(mode="json") for f in findings],
                ai_provider=provider_name,
            )
            result.raw = rep
            _Fallback().mark(result, self._last_fallback_reason)
            return result

        raw = self._parse(r)
        # Ensure the LLM's narrative is present; backfill deterministically if not.
        if not raw.get("summary_text") or not raw.get("recommendations"):
            from ..services.report_service import build_report_from_finding_dicts

            rep = build_report_from_finding_dicts(
                repository=repo.full_name,
                branch=repo.branch,
                raw_findings=[f.model_dump(mode="json") for f in findings],
                ai_provider=provider_name,
            )
            raw.setdefault("summary_text", rep.summary_text)
            raw.setdefault("recommendations", rep.recommendations)
        result.raw = raw
        return result
