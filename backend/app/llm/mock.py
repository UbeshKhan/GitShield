"""Fully functional offline (mock) provider.

The mock provider answers the same task contracts that real providers do,
backed by GitShield's deterministic analyzers. This makes the whole
pipeline runnable with zero API keys — essential for development, CI, and
low-resource development machines.

Task convention (shared by all providers):
the user prompt ends with a fenced JSON block containing::

    {"task": "<name>", "repo": {...}, "files": [...], "findings": [...]}

Task names: ``plan``, ``bug_detection``, ``security_analysis``,
``code_quality``, ``dependency_analysis``, ``report``.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from .base import LLMProvider, LLMResult

logger = logging.getLogger(__name__)

_TASK_RE = re.compile(r"```json\s*(\{.*\})\s*```", re.DOTALL)


class MockProvider(LLMProvider):
    """Deterministic, key-free provider backed by the built-in analyzers."""

    name = "mock"

    def __init__(self, model: str = "mock-heuristic-v1") -> None:
        super().__init__(model)

    def complete(self, system: str, user: str, *, max_tokens: int = 2048) -> LLMResult:
        payload = self._parse_task(user)
        if payload is None:
            return LLMResult(
                text=json.dumps({"findings": [], "notes": "mock provider: no task payload found"}),
                provider=self.name,
                model=self.model,
            )
        task = str(payload.get("task", ""))
        handler = _HANDLERS.get(task)
        if handler is None:
            return LLMResult(
                text=json.dumps({"findings": [], "notes": f"mock provider: unknown task {task!r}"}),
                provider=self.name,
                model=self.model,
            )
        result = handler(payload)
        return LLMResult(
            text=json.dumps(result, default=str),
            provider=self.name,
            model=self.model,
        )

    def _parse_task(self, user: str) -> dict[str, Any] | None:
        match = _TASK_RE.search(user)
        if not match:
            return None
        try:
            data = json.loads(match.group(1))
        except json.JSONDecodeError:
            logger.warning("mock provider: malformed task payload")
            return None
        return data if isinstance(data, dict) else None


# --------------------------------------------------------------------- #
# Task handlers
# --------------------------------------------------------------------- #


def _files_from_payload(payload: dict[str, Any]) -> list[Any]:
    """Return list[SourceFileContent] from the raw payload files."""
    from ..models import SourceFileContent

    out: list[SourceFileContent] = []
    for f in payload.get("files") or []:
        try:
            out.append(
                SourceFileContent(
                    path=str(f.get("path", "")),
                    content=str(f.get("content", "")),
                    size_bytes=int(f.get("size_bytes", 0)),
                    language=f.get("language"),
                )
            )
        except (TypeError, ValueError):
            continue
    return out


def _finding_dicts(findings: list[Any]) -> list[dict[str, Any]]:
    """Serialize Finding models for the JSON task contract."""
    return [f.model_dump(mode="json") for f in findings]


def _plan(payload: dict[str, Any]) -> dict[str, Any]:
    from ..agents.planner import _heuristic_plan
    from ..models import PlanAgentDecision

    files = _files_from_payload(payload)
    plan = _heuristic_plan(files)
    return {
        "enabled_agents": [d.value for d in plan.enabled_agents],
        "focus_files": plan.focus_files,
        "skipped": [d.value for d in PlanAgentDecision if d not in plan.enabled_agents],
        "rationale": plan.rationale,
    }


def _bug_detection(payload: dict[str, Any]) -> dict[str, Any]:
    from ..analyzers.static_analyzer import scan_static

    findings = scan_static(_files_from_payload(payload))
    return {"findings": _finding_dicts(findings)}


def _security_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    from ..analyzers.security_scanner import scan_security

    findings = scan_security(_files_from_payload(payload))
    return {"findings": _finding_dicts(findings)}


def _code_quality(payload: dict[str, Any]) -> dict[str, Any]:
    from ..analyzers.static_analyzer import scan_quality_extended

    findings = scan_quality_extended(_files_from_payload(payload))
    return {"findings": _finding_dicts(findings)}


def _dependency_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    from ..analyzers.dependency_scanner import scan_dependencies

    findings = scan_dependencies(_files_from_payload(payload))
    return {"findings": _finding_dicts(findings)}


def _report(payload: dict[str, Any]) -> dict[str, Any]:
    """Consolidate incoming findings: dedupe, prioritize, recommend."""
    from ..services.report_service import build_report_from_finding_dicts

    findings = payload.get("findings") or []
    repo = payload.get("repo") or {}
    report = build_report_from_finding_dicts(
        repository=f"{repo.get('owner', '?')}/{repo.get('name', '?')}",
        branch=str(repo.get("branch", "main")),
        raw_findings=findings,
        ai_provider="mock",
    )
    return {
        "summary_text": report.summary_text,
        "recommendations": report.recommendations,
        "findings": _finding_dicts(report.findings),
        "summary": report.summary.model_dump(mode="json"),
    }


def _verify_findings(payload: dict[str, Any]) -> dict[str, Any]:
    findings = payload.get("findings") or []
    verifications = []
    for f in findings:
        fid = str(f.get("id", ""))
        verifications.append(
            {
                "finding_id": fid,
                "status": "likely",
                "confidence": 0.8,
                "reasoning": "Verified by offline mock heuristic",
                "evidence_found": str(f.get("evidence") or ""),
            }
        )
    return {"verifications": verifications}


_HANDLERS: dict[str, Any] = {
    "plan": _plan,
    "bug_detection": _bug_detection,
    "security_analysis": _security_analysis,
    "code_quality": _code_quality,
    "dependency_analysis": _dependency_analysis,
    "report": _report,
    "verify_findings": _verify_findings,
}
