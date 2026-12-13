"""Analysis pipeline orchestration.

Wires together:

    GitHub Repository
        -> Repository Fetcher
        -> File Filtering
        -> Analysis Planner
        -> Bugs / Security / Quality
        -> Dependency Analysis
        -> Findings Merge
        -> AI Report Agent
        -> Final Report

Every step is a small function so the pipeline is easy to test in isolation
and to run in mock mode without a network.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..agents import (
    BugDetectionAgent,
    CodeQualityAgent,
    DependencyAnalysisAgent,
    PlannerAgent,
    ReportGenerationAgent,
    SecurityAnalysisAgent,
)
from ..code_intelligence import build_code_index
from ..code_intelligence.models import CodeIndex
from ..config import Settings, get_settings
from ..github_integration import FileFetcher, GitHubClient, GitHubRepository
from ..llm import LLMProvider, build_provider
from ..models import (
    AnalysisRun,
    AnalysisStatus,
    PlanAgentDecision,
    RepoMeta,
    Report,
    RepoSourceFile,
)
from ..storage import ReportStore, RunStore
from .report_service import build_report_from_finding_dicts, render_markdown

logger = logging.getLogger(__name__)


@dataclass
class PipelineOutput:
    """Everything a finished pipeline produces."""

    analysis_id: str
    report: Report
    markdown_path: str | None = None
    agents_run: list[str] = field(default_factory=list)
    fallbacks: list[str] = field(default_factory=list)


class AnalysisService:
    """Coordinates fetching, planning, analysing, and reporting."""

    def __init__(
        self,
        settings: Settings | None = None,
        provider: LLMProvider | None = None,
        github: GitHubClient | None = None,
        runs: RunStore | None = None,
        reports: ReportStore | None = None,
        user_id: str | None = None,
        provider_factory: Callable[[], LLMProvider] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.user_id = user_id
        # Provider construction is lazy so read-only endpoints (for example
        # polling a run) do not fail just because a scan provider has no key.
        self._provider = provider
        self._provider_factory = provider_factory
        self._provider_lock = threading.Lock()
        self.github = github or GitHubClient(settings=self.settings)
        self.runs = runs or RunStore()
        self.reports = reports or ReportStore()
        self._lock = threading.Lock()
        self._concurrency_semaphore = threading.BoundedSemaphore(
            max(1, self.settings.max_concurrent_analyses)
        )

    @property
    def provider(self) -> LLMProvider:
        """Resolve the selected provider on first use.

        Raises :class:`ProviderUnavailableError` when the provider is missing
        credentials; it never swaps in the mock provider.
        """
        if self._provider is None:
            with self._provider_lock:
                if self._provider is None:
                    factory = self._provider_factory or (
                        lambda: build_provider(self.settings)
                    )
                    self._provider = factory()
        return self._provider

    @provider.setter
    def provider(self, value: LLMProvider) -> None:
        self._provider = value

    # -- entry points ----------------------------------------------------- #
    def start_analysis(
        self,
        owner: str,
        name: str,
        branch: str | None = None,
        *,
        user_id: str | None = None,
    ) -> AnalysisRun:
        """Create a pending run; the caller triggers :meth:`execute` for it."""
        owner_id = user_id if user_id is not None else self.user_id
        run = AnalysisRun(user_id=owner_id, owner=owner, name=name, branch=branch or "main")
        self.runs.save_run(run)
        return run

    def start_in_background(
        self,
        owner: str,
        name: str,
        branch: str | None = None,
        *,
        user_id: str | None = None,
    ) -> AnalysisRun:
        """Create a run and execute it on a background thread."""
        run = self.start_analysis(owner, name, branch, user_id=user_id)
        t = threading.Thread(
            target=self._execute_and_persist,
            args=(run.id, owner, name, branch, run.user_id),
            name=f"analysis-{run.id}",
            daemon=True,
        )
        t.start()
        return run

    def _execute_and_persist(
        self, run_id: str, owner: str, name: str, branch: str, user_id: str | None = None
    ) -> None:
        self.runs.update(run_id, AnalysisStatus.RUNNING.value, started=True)
        try:
            with self._concurrency_semaphore:
                out = self.execute(owner, name, branch, user_id=user_id)
            self.runs.update(
                run_id,
                AnalysisStatus.COMPLETED.value,
                report_id=out.report.id,
                finished=True,
            )
        except Exception as exc:  # noqa: BLE001 - persist the failure
            logger.exception("analysis %s failed", run_id)
            self.runs.update(
                run_id,
                AnalysisStatus.FAILED.value,
                error=str(exc),
                finished=True,
            )

    # -- pipeline --------------------------------------------------------- #
    def execute(
        self,
        owner: str,
        name: str,
        branch: str | None = None,
        *,
        repo_meta: RepoMeta | None = None,
        files: list[RepoSourceFile] | None = None,
        user_id: str | None = None,
    ) -> PipelineOutput:
        owner_id = user_id if user_id is not None else self.user_id
        """Run the whole pipeline synchronously and return the report.

        Accepting pre-fetched ``repo_meta`` / ``files`` lets tests (and
        offline runs) skip the network layer entirely.
        """
        # 1) repository fetcher ------------------------------------------- #
        if repo_meta is None:
            repo_meta = self._fetch_repo_meta(owner, name, branch)
        eff_branch = branch or repo_meta.branch
        if files is None:
            files = self._fetch_files(repo_meta, eff_branch)
        if not files:
            logger.warning("No analyzable files found in %s@%s", repo_meta.full_name, eff_branch)

        # 2) file filtering ------------------------------------------------- #
        sf = [f.as_source_file() for f in files]

        # 2b) build code intelligence index (if enabled) -------------------- #
        code_index: CodeIndex | None = None
        if self.settings.code_intel_enabled:
            code_index = build_code_index(sf, max_files=self.settings.code_intel_max_files)

        # 3) planner --------------------------------------------------------- #
        planner = PlannerAgent(self.provider, code_index=code_index)
        plan = planner.run(sf, repo_meta)

        # 4) analysis agents --------------------------------------------------- #
        findings: list[Any] = []
        agents_run: list[str] = []
        fallbacks: list[str] = []

        def _run_agent(agent: Any) -> None:
            res = agent.run(sf, repo_meta.owner, repo_meta.name, eff_branch, plan=plan)
            agents_run.append(res.agent)
            if res.used_fallback:
                fallbacks.append(f"{res.agent}: {res.notes}")
            findings.extend(res.findings)

        if PlanAgentDecision.BUG_DETECTION in plan.enabled_agents:
            _run_agent(BugDetectionAgent(self.provider, code_index=code_index))
        if PlanAgentDecision.SECURITY in plan.enabled_agents:
            _run_agent(SecurityAnalysisAgent(self.provider, code_index=code_index))
        if PlanAgentDecision.CODE_QUALITY in plan.enabled_agents:
            _run_agent(CodeQualityAgent(self.provider, code_index=code_index))
        if PlanAgentDecision.DEPENDENCIES in plan.enabled_agents:
            _run_agent(DependencyAnalysisAgent(self.provider, code_index=code_index))

        # 5) findings merge ------------------------------------------------------ #
        from ..models import Finding
        from ..services.report_service import dedupe_and_prioritize
        from ..verification import FindingVerificationService

        raw_findings = [Finding.model_validate(f) if isinstance(f, dict) else f for f in findings]

        # 5b) finding verification ----------------------------------------------- #
        verifier = FindingVerificationService(self.provider)
        verified_pairs = verifier.verify_findings(raw_findings, sf, code_index)

        # Attach verification metadata to each finding
        verified_findings: list[Finding] = []
        for finding, vr in verified_pairs:
            finding.verification_status = vr.status.value
            finding.verification_confidence = vr.confidence
            finding.verification_reasoning = vr.reasoning
            # Preserve all findings (even rejected ones, but note status in extra or audit)
            verified_findings.append(finding)

        merged = dedupe_and_prioritize(verified_findings)

        # 6) report agent ------------------------------------------------------------ #
        report_agent = ReportGenerationAgent(self.provider)
        rep_result = report_agent.run(merged, repo_meta, self.provider.describe())
        if rep_result.used_fallback:
            fallbacks.append(f"report_generation: {rep_result.notes}")
        raw = rep_result.raw
        if isinstance(raw, dict):
            report = build_report_from_finding_dicts(
                repository=repo_meta.full_name,
                branch=eff_branch,
                raw_findings=merged_dicts(merged),
                ai_provider=self.provider.name,
                summary_text=raw.get("summary_text"),
                recommendations=raw.get("recommendations"),
            )
        else:
            report = build_report_from_finding_dicts(
                repository=repo_meta.full_name,
                branch=eff_branch,
                raw_findings=merged_dicts(merged),
                ai_provider=self.provider.name,
            )

        # 7) persist + markdown -------------------------------------------------------- #
        report.user_id = owner_id
        md_path = render_markdown(report, self.settings.reports_dir)
        self.reports.save(report, markdown_path=md_path, user_id=owner_id)

        return PipelineOutput(
            analysis_id="",
            report=report,
            markdown_path=md_path,
            agents_run=agents_run,
            fallbacks=fallbacks,
        )

    # -- fetchers --------------------------------------------------------------- #
    def _fetch_repo_meta(self, owner: str, name: str, branch: str | None) -> RepoMeta:
        repo = GitHubRepository(owner, name, branch or "main")
        payload = self.github.get_repo(owner, name)
        meta = repo.metadata_from_payload(payload)
        if not branch:
            meta.branch = meta.default_branch
        return meta

    def _fetch_files(self, meta: RepoMeta, branch: str) -> list[RepoSourceFile]:
        fetcher = FileFetcher(self.github, self.settings)
        return fetcher.fetch_source_files(meta.owner, meta.name, branch)


def merged_dicts(findings: list[Any]) -> list[dict[str, Any]]:
    """Normalise merged findings to plain dicts for the report builder."""
    out: list[dict[str, Any]] = []
    for f in findings:
        if isinstance(f, dict):
            out.append(f)
        else:
            out.append(f.model_dump(mode="json"))
    return out
