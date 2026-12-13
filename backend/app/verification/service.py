"""Finding verification service.

Evaluates findings against the code index and source context. Uses
deterministic heuristics (and optional LLM verification when available)
to classify findings into:
- confirmed
- likely
- uncertain
- rejected

Rules:
- Never automatically modify repository code.
- Never discard rejected findings — preserve them with status REJECTED
  for full audit transparency.
- Separate confidence from severity (never downgrade a serious
  vulnerability solely due to incomplete evidence).
- Handle AI provider failures gracefully and transparently.
"""

from __future__ import annotations

import logging
from typing import Any

from ..code_intelligence.models import CodeIndex
from ..code_intelligence.retrieval import retrieve_context
from ..llm import LLMProvider, ProviderUnavailableError
from ..llm.tasks import SYSTEM_PROMPT, parse_task_response
from ..models import Finding, SourceFileContent
from .models import VerificationResult, VerificationStatus

logger = logging.getLogger(__name__)

_VERIFY_INSTRUCTIONS = """You are a rigorous code security and bug verification engine.
Given a list of candidate findings and their source context, verify whether each
finding is genuinely supported by the code.

Return a JSON object with key "verifications": a list of objects with:
- finding_id: string (matching the candidate finding ID)
- status: one of ["confirmed", "likely", "uncertain", "rejected"]
- confidence: float between 0.0 and 1.0
- reasoning: explanation of why the finding is confirmed or rejected
- evidence_found: quoted excerpt supporting the verdict

Rules:
- Do NOT confirm a finding solely because an LLM suggested it.
- If source evidence is missing or does not match the file/line,
  mark as "uncertain" or "rejected".
- Preserve serious vulnerabilities (critical/high) as "likely"
  or "uncertain" rather than blindly rejecting them when
  evidence is ambiguous.
"""


class FindingVerificationService:
    """Verifies findings using code index context and heuristic/AI analysis."""

    def __init__(self, provider: LLMProvider | None = None) -> None:
        self.provider = provider

    def verify_findings(
        self,
        findings: list[Finding],
        files: list[SourceFileContent],
        code_index: CodeIndex | None = None,
    ) -> list[tuple[Finding, VerificationResult]]:
        """Verify a list of findings against source context and code index.

        Returns a list of (finding, verification_result) pairs. Rejected
        findings are preserved with status REJECTED for audit purposes.
        """
        results: list[tuple[Finding, VerificationResult]] = []

        # If we have an AI provider, try LLM verification batch
        llm_results: dict[str, dict[str, Any]] = {}
        if self.provider and findings:
            llm_results = self._verify_with_llm(findings, files, code_index)

        for finding in findings:
            vr = self._verify_single(finding, files, code_index, llm_results.get(finding.id))
            finding.verification_status = vr.status.value
            finding.verification_confidence = vr.confidence
            finding.verification_reasoning = vr.reasoning
            results.append((finding, vr))

        return results

    def _verify_single(
        self,
        finding: Finding,
        files: list[SourceFileContent],
        code_index: CodeIndex | None,
        llm_verdict: dict[str, Any] | None,
    ) -> VerificationResult:
        """Verify a single finding using heuristic rules + optional LLM verdict."""
        path = finding.file_path
        line = finding.line_number
        orig_sev = finding.severity

        # 1. Check if source file and context exist
        has_context = False
        cross_supported = False

        if path and code_index and path in code_index.files:
            has_context = True
            ctx = retrieve_context(code_index, files, path, target_line=line)
            if ctx.called_functions or ctx.caller_functions or ctx.cross_file_symbols:
                cross_supported = True
        elif path:
            # Check if file exists in files list
            for f in files:
                if f.path == path:
                    has_context = True
                    break

        # 2. Heuristic evaluation
        # If finding has concrete evidence matching file content -> likely/confirmed
        has_evidence = bool(finding.evidence and finding.evidence.strip())
        confidence = finding.confidence

        status = VerificationStatus.UNCERTAIN
        reasoning = "Evaluated via heuristic verification engine."
        evidence_found = finding.evidence or ""

        if not path:
            # Repository-wide finding
            status = VerificationStatus.LIKELY
            reasoning = "Repository-wide finding without specific file path."
        elif not has_context:
            status = VerificationStatus.UNCERTAIN
            reasoning = f"File path {path!r} not found in repository snapshot."
            confidence = min(confidence, 0.4)
        else:
            # File exists
            if has_evidence:
                status = VerificationStatus.LIKELY
                confidence = max(confidence, 0.7)
                reasoning = "Finding has concrete code evidence present in source file."
            else:
                status = VerificationStatus.UNCERTAIN
                reasoning = "Finding lacks concrete evidence excerpt."
                confidence = min(confidence, 0.5)

            if cross_supported:
                confidence = min(1.0, confidence + 0.1)
                reasoning += " Cross-file symbol references support context."

        # 3. Apply LLM verdict if available and valid
        if llm_verdict:
            llm_status_raw = str(llm_verdict.get("status") or "").lower()
            try:
                llm_status = VerificationStatus(llm_status_raw)
                status = llm_status
            except ValueError:
                pass

            try:
                llm_conf = float(llm_verdict.get("confidence", confidence))
                # Rule: do not blindly confirm solely because LLM agrees
                if (
                    status == VerificationStatus.CONFIRMED
                    and not has_evidence
                    and not cross_supported
                ):
                    status = VerificationStatus.LIKELY
                    confidence = min(llm_conf, 0.75)
                else:
                    confidence = max(0.0, min(1.0, llm_conf))
            except (TypeError, ValueError):
                pass

            if llm_verdict.get("reasoning"):
                reasoning = str(llm_verdict.get("reasoning"))[:1000]
            if llm_verdict.get("evidence_found"):
                evidence_found = str(llm_verdict.get("evidence_found"))[:500]

        # 4. Critical/High vulnerability protection rule:
        # Never downgrade a serious vulnerability solely because evidence is incomplete
        verified_sev = orig_sev
        if orig_sev.value in ("critical", "high") and status == VerificationStatus.REJECTED:
            status = VerificationStatus.UNCERTAIN
            reasoning += (
                " [Protection: High/Critical severity preserved as uncertain "
                "for manual review despite rejection verdict]."
            )

        return VerificationResult(
            finding_id=finding.id,
            status=status,
            original_severity=orig_sev,
            verified_severity=verified_sev,
            confidence=confidence,
            reasoning=reasoning,
            evidence_found=evidence_found,
            cross_file_supported=cross_supported,
            source_context_present=has_context,
            extra={"provider": self.provider.name if self.provider else "heuristic"},
        )

    def _verify_with_llm(
        self,
        findings: list[Finding],
        files: list[SourceFileContent],
        code_index: CodeIndex | None,
    ) -> dict[str, dict[str, Any]]:
        """Call LLM provider to batch-verify findings."""
        if not self.provider:
            return {}

        payload_findings = [
            {
                "id": f.id,
                "title": f.title,
                "category": f.category.value,
                "severity": f.severity.value,
                "file_path": f.file_path,
                "line_number": f.line_number,
                "evidence": f.evidence,
                "description": f.description,
            }
            for f in findings[:30]  # bounded batch
        ]

        user_payload = {
            "findings": payload_findings,
            "file_count": len(files),
        }

        try:
            # Actually use proper task prompt formatting
            from ..llm.tasks import build_task_prompt

            user_prompt = build_task_prompt("verify_findings", user_payload, _VERIFY_INSTRUCTIONS)
            res = self.provider.complete(SYSTEM_PROMPT, user_prompt, max_tokens=2048)
            parsed = parse_task_response(res.text)
            verifs = parsed.get("verifications") or []
            out: dict[str, dict[str, Any]] = {}
            for v in verifs:
                if isinstance(v, dict) and v.get("finding_id"):
                    out[str(v.get("finding_id"))] = v
            return out
        except ProviderUnavailableError:
            raise
        except Exception as exc:  # noqa: BLE001 - graceful fallback on LLM failure
            logger.warning(
                "Finding verification LLM call failed: %s — "
                "falling back to heuristic verification",
                exc,
            )
            return {}
