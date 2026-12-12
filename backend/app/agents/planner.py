"""Planner agent.

Understands the repository structure and decides which downstream agents
should run, which files deserve focus, and what to skip.

Adapted from the Apache-2.0 devops-incident-agent planner pattern: decide
up-front, explain the decision, fall back deterministically.
"""

from __future__ import annotations

import logging
from typing import Any

from ..models import Plan, PlanAgentDecision, RepoMeta, SourceFileContent
from ..utils.file_filter import is_dependency_manifest
from .base import Agent

logger = logging.getLogger(__name__)

_MAX_FOCUS_FILES = 40

_PLAN_INSTRUCTIONS = """Produce a plan as a JSON object with keys:
- enabled_agents: list drawn from ["bug_detection","security_analysis",
  "code_quality","dependency_analysis"]
- focus_files: up to 40 repository-relative paths most worth analyzing
- skipped: agent names you decided not to run
- rationale: one or two sentences explaining the plan

Only enable an agent when the repository has content that agent can
actually inspect. Always include bug_detection and security_analysis for
source code. Enable dependency_analysis only when dependency manifests
are present.
"""


class PlannerAgent(Agent):
    """Decides the analysis plan for a repository snapshot."""

    name = "planner"

    def run(
        self,
        files: list[SourceFileContent],
        repo: RepoMeta | None = None,
    ) -> Plan:
        if self.provider.is_mock:
            return _heuristic_plan(files)

        result = self._ask(
            "plan",
            {
                "files": [
                    {"path": f.path, "size_bytes": f.size_bytes, "language": f.language}
                    for f in files[:500]
                ]
            },
            _PLAN_INSTRUCTIONS,
        )
        if result is None:
            return _heuristic_plan(files)
        raw = self._parse(result)
        plan = _plan_from_raw(raw, files)
        if not plan.enabled_agents:
            return _heuristic_plan(files)
        return plan


def _plan_from_raw(raw: dict[str, Any], files: list[SourceFileContent]) -> Plan:
    """Build a Plan from parsed LLM output, dropping invalid entries."""
    known = {f.path for f in files}
    wanted: list[PlanAgentDecision] = []
    raw_agents = raw.get("enabled_agents") or []
    for item in raw_agents:
        try:
            d = PlanAgentDecision(str(item).lower())
        except ValueError:
            continue
        if d not in wanted:
            wanted.append(d)
    focus = [p for p in (raw.get("focus_files") or []) if p in known][:_MAX_FOCUS_FILES]
    rationale = str(raw.get("rationale") or "planner-selected agents")[:500]
    skipped = [str(s) for s in (raw.get("skipped") or [])][:10]
    return Plan(enabled_agents=wanted, focus_files=focus, rationale=rationale, skipped=skipped)


def _heuristic_plan(files: list[SourceFileContent]) -> Plan:
    """Deterministic plan: what a reasonable analyst would always do."""
    enabled = [
        PlanAgentDecision.BUG_DETECTION,
        PlanAgentDecision.SECURITY,
        PlanAgentDecision.CODE_QUALITY,
    ]
    has_manifest = any(is_dependency_manifest(f.path) for f in files)
    if has_manifest:
        enabled.append(PlanAgentDecision.DEPENDENCIES)

    # Focus: largest source files first (likely where most of the logic is).
    by_size = sorted(files, key=lambda f: f.size_bytes, reverse=True)
    focus = [f.path for f in by_size if not is_dependency_manifest(f.path)][:_MAX_FOCUS_FILES]

    manifest_files = [f.path for f in files if is_dependency_manifest(f.path)][:10]
    rationale = (
        "Heuristic plan: always analyse source for bugs, security and quality; "
        f"dependency analysis enabled because {len(manifest_files)} manifest(s) found."
        if has_manifest
        else "Heuristic plan: standard bug, security and quality analysis; no "
        "dependency manifests found."
    )
    skipped = [d.value for d in PlanAgentDecision if d not in enabled]
    return Plan(
        enabled_agents=enabled,
        focus_files=focus,
        rationale=rationale,
        skipped=skipped,
    )
