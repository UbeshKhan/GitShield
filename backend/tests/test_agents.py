"""Tests for the analysis agents and the AI provider layer."""

from __future__ import annotations

import json

import pytest
from app.agents import (
    BugDetectionAgent,
    DependencyAnalysisAgent,
    ReportGenerationAgent,
    SecurityAnalysisAgent,
)
from app.config import Settings
from app.llm import LLMProvider, LLMResult, MockProvider, build_provider
from app.llm.base import ProviderUnavailableError
from app.models import RepoMeta, Severity


# --------------------------------------------------------------------- #
# Provider selection (no keys required)
# --------------------------------------------------------------------- #
def _settings(**kw) -> Settings:
    base = dict(ai_provider="mock", database_path=":memory:", reports_dir="reports")
    base.update(kw)
    return Settings(_env_file=None, **base)


def test_factory_raises_when_selected_provider_has_no_key():
    """A real provider never silently degrades to the mock engine."""
    s = _settings(ai_provider="gemini", gemini_api_key=None)
    with pytest.raises(ProviderUnavailableError, match="Gemini"):
        build_provider(s)


def test_factory_defaults_to_adaption():
    assert Settings.model_fields["ai_provider"].default == "adaption"
    s = _settings(ai_provider="adaption", adaption_api_key="test-adaption-key")
    p = build_provider(s)
    assert p.name == "adaption"
    assert p.model == "deepseek-v4-flash"


def test_factory_selects_gemini_when_key_present():
    s = _settings(ai_provider="gemini", gemini_api_key="sk-gemini-test")
    p = build_provider(s)
    assert p.name == "gemini"
    assert p.model == "gemini-2.0-flash"


def test_factory_selects_groq_when_key_present():
    s = _settings(ai_provider="groq", groq_api_key="gsk-test")
    p = build_provider(s)
    assert p.name == "groq"


def test_factory_explicit_mock():
    s = _settings(ai_provider="mock")
    assert build_provider(s).name == "mock"


def test_factory_rejects_unknown_provider():
    s = _settings(ai_provider="mock")
    with pytest.raises(ValueError):
        build_provider(s, name="not-a-provider")


# --------------------------------------------------------------------- #
# A fake LLM provider for agent tests
# --------------------------------------------------------------------- #
class FakeLLM(LLMProvider):
    """Returns canned JSON for a given task."""

    name = "fake"

    def __init__(self, payload: dict) -> None:
        super().__init__("fake-model")
        self.payload = payload

    def complete(self, system: str, user: str, *, max_tokens: int = 2048) -> LLMResult:
        return LLMResult(text=json.dumps(self.payload), provider=self.name, model="fake-model")


def _findings_payload() -> dict:
    return {
        "findings": [
            {
                "title": "Suspicious token handling",
                "description": "A token is compared with == instead of hmac.compare_digest.",
                "severity": "high",
                "category": "security",
                "file_path": "app/unsafe.py",
                "line_number": 9,
                "evidence": "if token == stored:",
                "explanation": "Timing attack.",
                "suggested_fix": "Use hmac.compare_digest.",
                "confidence": 0.8,
            },
            {
                # Hallucinated path — must be dropped.
                "title": "Ghost finding",
                "file_path": "does/not/exist.py",
                "line_number": 1,
            },
        ]
    }


def test_agent_uses_llm_findings_and_drops_hallucinations(sample_files_fixture):
    provider = FakeLLM(_findings_payload())
    agent = SecurityAnalysisAgent(provider)
    result = agent.run(sample_files_fixture, "o", "r")
    assert not result.used_fallback
    titles = [f.title for f in result.findings]
    assert "Suspicious token handling" in titles
    assert "Ghost finding" not in titles
    kept = [f for f in result.findings if f.title == "Suspicious token handling"][0]
    assert kept.detection_source.value == "ai"
    assert kept.severity == Severity.HIGH


def test_agent_falls_back_when_provider_fails(sample_files_fixture):
    class Boom(LLMProvider):
        name = "boom"

        def complete(self, system, user, *, max_tokens=2048):
            raise RuntimeError("down")

    agent = BugDetectionAgent(Boom())
    result = agent.run(sample_files_fixture, "o", "r")
    assert result.used_fallback
    # Fallback = deterministic static scanner; it found real issues in the sample.
    assert len(result.findings) > 0
    assert all(f.detection_source.value == "scanner" for f in result.findings)


# --------------------------------------------------------------------- #
# Mock provider task contract
# --------------------------------------------------------------------- #
def test_mock_provider_answers_security_task(sample_files_fixture):
    provider = MockProvider()
    agent = SecurityAnalysisAgent(provider)
    result = agent.run(sample_files_fixture, "o", "r")
    assert result.used_fallback  # mock is a deterministic fallback
    assert any(f.category.value == "security" for f in result.findings)
    assert any(
        "credential" in f.title.lower() or "secret" in f.title.lower() for f in result.findings
    )


def test_dependency_agent_only_reports_manifests(sample_files_fixture):
    provider = MockProvider()
    agent = DependencyAnalysisAgent(provider)
    result = agent.run(sample_files_fixture, "o", "r")
    for f in result.findings:
        assert f.category.value == "dependency"
        assert f.file_path in ("requirements.txt", "package.json")


def test_dependency_agent_no_manifests(sample_files_fixture):
    provider = MockProvider()
    from app.models import SourceFileContent

    files = [SourceFileContent(path="a.py", content="x=1", size_bytes=3)]
    agent = DependencyAnalysisAgent(provider)
    result = agent.run(files, "o", "r")
    assert result.findings == []
    assert "no dependency manifests" in result.notes


# --------------------------------------------------------------------- #
# Report generation agent
# --------------------------------------------------------------------- #
def test_report_agent_mock_produces_narrative(sample_files_fixture):
    provider = MockProvider()
    agent = ReportGenerationAgent(provider)
    from app.agents import BugDetectionAgent

    bug = BugDetectionAgent(provider).run(sample_files_fixture, "o", "r")
    sec = SecurityAnalysisAgent(provider).run(sample_files_fixture, "o", "r")
    findings = bug.findings + sec.findings

    repo = RepoMeta(owner="demo", name="repo", full_name="demo/repo", branch="main")
    result = agent.run(findings, repo, provider_name="mock")
    raw = result.raw
    assert raw is not None
    assert raw.summary_text
    assert isinstance(raw.recommendations, list)


def test_report_agent_llm_narrative_used_when_available(sample_files_fixture):
    provider = FakeLLM(
        {
            "summary_text": "Custom narrative.",
            "recommendations": ["do a thing"],
        }
    )
    agent = ReportGenerationAgent(provider)
    repo = RepoMeta(owner="demo", name="repo", full_name="demo/repo", branch="main")
    result = agent.run([], repo, provider_name="fake")
    assert result.raw["summary_text"] == "Custom narrative."
    assert result.raw["recommendations"] == ["do a thing"]
    assert not result.used_fallback
