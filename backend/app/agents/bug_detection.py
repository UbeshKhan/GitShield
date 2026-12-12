"""Bug detection agent.

Identifies potential logical errors and suspicious code patterns, and
explains likely runtime failures.
"""

from __future__ import annotations

import logging

from ..analyzers import scan_static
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

_INSTRUCTIONS = """You are detecting likely bugs and suspicious code patterns.
Return JSON: {"findings": [ {title, description, severity, category,
file_path, line_number, evidence, explanation, suggested_fix, confidence} ]}

Rules:
- severity is one of: critical, high, medium, low, info
- category must be "bug"
- file_path must be one of the provided paths (relative, no leading /)
- line_number is 1-based and must point at a real line in that file
- evidence is a short (<=3 lines) excerpt of the actual code
- Only report what you can point to in the provided files. If unsure, set
  confidence below 0.6 rather than inventing an issue.
- Prefer high-signal issues: real logic errors, wrong assumptions, off-by-one,
  unhandled exceptions, incorrect comparisons, resource leaks.
"""


class BugDetectionAgent(Agent):
    """Detects logical bugs and suspicious patterns in source files."""

    name = "bug_detection"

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
            result.findings = scan_static(files)
            _Fallback().mark(result, "mock provider -> deterministic static scanner")
            return result

        target = files
        if plan and plan.focus_files:
            focus_set = set(plan.focus_files)
            narrowed = [f for f in files if f.path in focus_set]
            if narrowed:
                target = narrowed

        r = self._ask(
            "bug_detection",
            {
                "repo": repo_payload(owner, repo_name, branch),
                "files": files_payload(target, code_index=self.code_index),
            },
            _INSTRUCTIONS,
            max_tokens=4096,
        )
        if r is None:
            result.findings = scan_static(target)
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
