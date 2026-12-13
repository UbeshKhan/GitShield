"""Analysis-run domain models."""

from __future__ import annotations

import uuid
from enum import Enum

from pydantic import BaseModel, Field


class AnalysisStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PlanAgentDecision(str, Enum):
    """Which analyses the planner agent decided to run."""

    BUG_DETECTION = "bug_detection"
    SECURITY = "security_analysis"
    CODE_QUALITY = "code_quality"
    DEPENDENCIES = "dependency_analysis"


class Plan(BaseModel):
    """The planner agent's output: which agents to run and why."""

    enabled_agents: list[PlanAgentDecision] = Field(default_factory=list)
    focus_files: list[str] = Field(default_factory=list)
    rationale: str = ""
    skipped: list[str] = Field(default_factory=list)


class AnalysisRun(BaseModel):
    """A tracked analysis job."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:16])
    user_id: str | None = None
    owner: str
    name: str
    branch: str = "main"
    status: AnalysisStatus = AnalysisStatus.PENDING
    plan: Plan | None = None
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    report_id: str | None = None

    def progress(self) -> str:
        return self.status.value
