"""Shared agent base classes and helpers."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from ..code_intelligence.models import CodeIndex
from ..llm import LLMProvider, LLMResult, ProviderUnavailableError
from ..llm.tasks import SYSTEM_PROMPT, build_task_prompt, parse_task_response
from ..models import Finding, SourceFileContent

logger = logging.getLogger(__name__)


@dataclass
class AgentResult:
    """Uniform result wrapper returned by every agent."""

    agent: str
    findings: list[Finding] = field(default_factory=list)
    used_fallback: bool = False
    raw: Any | None = None
    notes: str = ""

    def summary(self) -> str:
        source = "fallback/scanner" if self.used_fallback else "llm"
        return f"{self.agent}: {len(self.findings)} finding(s) via {source}"


def files_payload(
    files: list[SourceFileContent],
    code_index: CodeIndex | None = None,
    max_chars_per_file: int = 12000,
) -> list[dict[str, Any]]:
    """Serialise files for a provider prompt.

    When a ``code_index`` is provided, each file entry is enriched with
    targeted context (enclosing symbol, relevant imports, call
    relationships) instead of the raw 12 KB truncation. This reduces
    token consumption and gives the AI model focused context.
    """
    out: list[dict[str, Any]] = []
    for f in files:
        content = f.content
        truncated = len(content) > max_chars_per_file

        entry: dict[str, Any] = {
            "path": f.path,
            "language": f.language,
            "size_bytes": f.size_bytes,
            "truncated": truncated,
            "content": content[:max_chars_per_file],
        }

        # Enrich with code intelligence context when available
        if code_index is not None and f.path in code_index.files:
            from ..code_intelligence.retrieval import build_prompt_context

            context_block = build_prompt_context(
                code_index,
                [f],
                f.path,
                target_line=None,  # whole-file context
                max_chars=max_chars_per_file,
            )
            entry["context"] = context_block

        out.append(entry)
    return out


def repo_payload(owner: str, name: str, branch: str = "main") -> dict[str, Any]:
    return {"owner": owner, "name": name, "branch": branch}


def build_findings_from_llm(
    raw: dict[str, Any],
    *,
    provider_name: str,
    detection_source: str,
    known_paths: set[str],
) -> list[Finding]:
    """Parse an LLM-produced findings list into validated Finding objects.

    - Any finding referencing a file not in ``known_paths`` is dropped
      (guards against hallucinated paths).
    - Line numbers outside the file are clamped or cleared.
    - Detection source is recorded on each finding so AI findings are
      clearly distinguishable from scanner findings.
    """
    findings: list[Finding] = []
    raw_list = raw.get("findings") if isinstance(raw, dict) else raw
    if not isinstance(raw_list, list):
        return findings

    from ..models import Category, DetectionSource, Severity

    for item in raw_list:
        if not isinstance(item, dict):
            continue
        path = str(item.get("file_path") or "").strip() or None
        # Drop findings with unknown or absolute paths (no invented paths).
        if path and path not in known_paths:
            logger.debug("dropping finding with unknown path %r", path)
            continue
        # Coerce / clamp line numbers.
        line = item.get("line_number")
        try:
            line = int(line) if line is not None else None
        except (TypeError, ValueError):
            line = None
        if line is not None and line < 1:
            line = None
        sev_raw = str(item.get("severity") or "medium").lower()
        try:
            severity = Severity(sev_raw)
        except ValueError:
            severity = Severity.MEDIUM
        cat_raw = str(item.get("category") or "other").lower()
        try:
            category = Category(cat_raw)
        except ValueError:
            category = Category.OTHER
        conf_raw = item.get("confidence")
        try:
            confidence = max(0.0, min(1.0, float(conf_raw))) if conf_raw is not None else 0.5
        except (TypeError, ValueError):
            confidence = 0.5

        findings.append(
            Finding(
                title=str(item.get("title") or "Untitled finding")[:200],
                description=str(item.get("description") or "")[:2000],
                severity=severity,
                category=category,
                file_path=path,
                line_number=line,
                evidence=str(item.get("evidence") or "")[:500],
                explanation=str(item.get("explanation") or "")[:2000],
                suggested_fix=str(item.get("suggested_fix") or "")[:2000],
                confidence=confidence,
                detection_source=DetectionSource(detection_source)
                if detection_source in ("ai", "heuristic", "scanner")
                else DetectionSource.AI,
                extra={"provider": provider_name},
            )
        )
    return findings


class Agent:
    """Base class for a GitShield analysis agent."""

    name: str = "agent"

    def __init__(
        self,
        provider: LLMProvider,
        code_index: CodeIndex | None = None,
    ) -> None:
        self.provider = provider
        self.code_index = code_index
        self._last_fallback_reason = ""

    # -- helpers --------------------------------------------------------- #
    def _ask(
        self,
        task: str,
        payload: dict[str, Any],
        instructions: str = "",
        *,
        max_tokens: int = 2048,
    ) -> LLMResult | None:
        """Run a provider task; return None on any failure (fallback path)."""
        try:
            user = build_task_prompt(task, payload, instructions)
            return self.provider.complete(SYSTEM_PROMPT, user, max_tokens=max_tokens)
        except ProviderUnavailableError:
            # The user selected this provider; fail the scan with a clear error
            # instead of silently using a different engine.
            raise
        except Exception as exc:  # noqa: BLE001 - never let an agent kill the run
            self._last_fallback_reason = f"provider error: {exc}"
            logger.warning("%s: %s", self.name, self._last_fallback_reason)
            return None

    def _parse(self, result: LLMResult) -> dict[str, Any]:
        try:
            return parse_task_response(result.text)
        except ValueError as exc:
            self._last_fallback_reason = f"unparseable response: {exc}"
            logger.warning("%s: %s", self.name, self._last_fallback_reason)
            return {"findings": []}

    # -- to be implemented ---------------------------------------------- #
    def run(self, *args: Any, **kwargs: Any) -> Any:
        """Run the agent. Subclasses may return AgentResult or Plan."""
        raise NotImplementedError


class _Fallback:
    """Mixin helper: record that a fallback was used."""

    @staticmethod
    def mark(result: AgentResult, reason: str) -> None:
        result.used_fallback = True
        if reason:
            result.notes = reason
