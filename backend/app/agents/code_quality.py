"""Code quality agent.

Identifies maintainability issues, duplication, and complexity, and
recommends improvements.
"""

from __future__ import annotations

import logging

from ..analyzers import scan_quality_extended
from ..models import Plan, SourceFileContent
from .base import (
    Agent,
    AgentResult,
    _Fallback,
    build_findings_from_llm,
    files_payload,
    repo_payload,
)

logger = logging.getLogger(__name__)

_INSTRUCTIONS = """You are reviewing code quality and maintainability.
Return JSON: {"findings": [ {title, description, severity, category,
file_path, line_number, evidence, explanation, suggested_fix, confidence} ]}

Rules:
- category must be "quality"
- Look for: high complexity, code duplication, dead code, poor naming,
  long functions/files, missing error handling, magic numbers, and
  maintainability concerns.
- file_path must be one of the provided paths.
- evidence is a short (<=3 lines) excerpt of the actual code.
- Only report what you can point to in the provided files.
"""


class CodeQualityAgent(Agent):
    """Assesses maintainability, duplication, and complexity."""

    name = "code_quality"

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
        known = {f.path for f in files}

        if self.provider.is_mock:
            result.findings = scan_quality_extended(files)
            _Fallback().mark(result, "mock provider -> deterministic quality scanner")
            return result

        target = files
        if plan and plan.focus_files:
            focus_set = set(plan.focus_files)
            narrowed = [f for f in files if f.path in focus_set]
            if narrowed:
                target = narrowed

        r = self._ask(
            "code_quality",
            {
                "repo": repo_payload(owner, repo_name, branch),
                "files": files_payload(target, code_index=self.code_index),
            },
            _INSTRUCTIONS,
            max_tokens=4096,
        )
        if r is None:
            result.findings = scan_quality_extended(target)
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
