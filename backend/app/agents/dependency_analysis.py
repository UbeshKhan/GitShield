"""Dependency analysis agent.

Examines dependency manifests, identifies outdated or vulnerable
dependencies where reliable data is available (embedded knowledge base),
and flags unpinned / wild-card versions.
"""

from __future__ import annotations

import logging

from ..analyzers import scan_dependencies
from ..models import Plan, SourceFileContent
from ..utils.file_filter import is_dependency_manifest
from .base import (
    Agent,
    AgentResult,
    _Fallback,
    build_findings_from_llm,
    files_payload,
    repo_payload,
)

logger = logging.getLogger(__name__)

_INSTRUCTIONS = """You are analysing dependency manifests for risk.
Return JSON: {"findings": [ {title, description, severity, category,
file_path, line_number, evidence, explanation, suggested_fix, confidence} ]}

Rules:
- category must be "dependency"
- Identify: unpinned or wildcard versions, known-vulnerable pinned versions
  (only where you are confident), and supply-chain risk from VCS/editable
  install references.
- file_path must be one of the provided manifest paths.
- Only report what is present in the provided manifests.
- If no reliable vulnerability data applies, say so rather than inventing CVEs.
"""


class DependencyAnalysisAgent(Agent):
    """Inspects dependency manifests for risk."""

    name = "dependency_analysis"

    def run(
        self,
        files: list[SourceFileContent],
        owner: str,
        repo_name: str,
        branch: str = "main",
        *,
        plan: Plan | None = None,
    ) -> AgentResult:
        result = AgentResult(agent=self.name)
        manifests = [f for f in files if is_dependency_manifest(f.path)]
        known = {f.path for f in manifests}
        if not manifests:
            result.notes = "no dependency manifests found"
            return result

        if self.provider.is_mock:
            result.findings = scan_dependencies(manifests)
            _Fallback().mark(result, "mock provider -> deterministic dependency scanner")
            return result

        r = self._ask(
            "dependency_analysis",
            {"repo": repo_payload(owner, repo_name, branch), "files": files_payload(manifests)},
            _INSTRUCTIONS,
            max_tokens=4096,
        )
        if r is None:
            result.findings = scan_dependencies(manifests)
            _Fallback().mark(result, self._last_fallback_reason)
            return result
        raw = self._parse(r)
        result.findings = build_findings_from_llm(
            raw,
            provider_name=self.provider.name,
            detection_source="ai",
            known_paths=known,
        )
        result.raw = raw
        return result
