"""GitShield analysis agents.

Each agent is a focused unit that turns repository data into findings or a
report. Agents are provider-aware: when the active LLM provider is a real
one they ask it for structured findings; when it is the mock provider (or
when a provider fails) they fall back to the deterministic analyzers so a
run always produces something useful.

All agents are read-only: they never execute repository code.
"""

from .base import Agent, AgentResult
from .bug_detection import BugDetectionAgent
from .code_quality import CodeQualityAgent
from .dependency_analysis import DependencyAnalysisAgent
from .planner import PlannerAgent
from .report_generation import ReportGenerationAgent
from .security_analysis import SecurityAnalysisAgent

__all__ = [
    "Agent",
    "AgentResult",
    "PlannerAgent",
    "BugDetectionAgent",
    "SecurityAnalysisAgent",
    "CodeQualityAgent",
    "DependencyAnalysisAgent",
    "ReportGenerationAgent",
]
