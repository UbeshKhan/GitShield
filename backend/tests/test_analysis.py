"""Tests for the analysis pipeline, findings, and the analysis API."""

from __future__ import annotations

import pytest
from app.models import Category, DetectionSource, Finding, Plan, PlanAgentDecision, Severity
from app.services import dedupe_and_prioritize


# --------------------------------------------------------------------- #
# Findings validation
# --------------------------------------------------------------------- #
def test_finding_rejects_absolute_path():
    with pytest.raises(ValueError):
        Finding(title="x", file_path="/etc/passwd")


def test_finding_rejects_traversal_path():
    with pytest.raises(ValueError):
        Finding(title="x", file_path="..\\..\\secrets.txt")


def test_finding_accepts_relative_path():
    f = Finding(title="x", file_path="a/b.py", line_number=3)
    assert f.file_path == "a/b.py"


def test_finding_line_number_positive():
    with pytest.raises(ValueError):
        Finding(title="x", file_path="a.py", line_number=0)


def test_finding_key_is_stable():
    a = Finding(title="Bug", category=Category.BUG, file_path="a.py", line_number=1)
    b = Finding(title="Bug", category=Category.BUG, file_path="a.py", line_number=1)
    assert a.key() == b.key()


def test_dedupe_and_prioritize_orders_by_severity():
    low = Finding(title="l", severity=Severity.LOW, file_path="a.py")
    crit = Finding(title="c", severity=Severity.CRITICAL, file_path="b.py")
    dup = Finding(title="c", severity=Severity.CRITICAL, file_path="b.py")
    merged = dedupe_and_prioritize([low, crit, dup])
    assert len(merged) == 2
    assert merged[0].severity == Severity.CRITICAL
    assert merged[1].severity == Severity.LOW


# --------------------------------------------------------------------- #
# Planner
# --------------------------------------------------------------------- #
from app.agents.planner import PlannerAgent, _heuristic_plan  # noqa: E402

from tests.conftest import sample_files  # noqa: E402


def test_heuristic_plan_enables_dependencies_when_manifests_present():
    plan = _heuristic_plan(sample_files())
    assert PlanAgentDecision.DEPENDENCIES in plan.enabled_agents
    assert PlanAgentDecision.BUG_DETECTION in plan.enabled_agents
    assert PlanAgentDecision.SECURITY in plan.enabled_agents
    assert PlanAgentDecision.CODE_QUALITY in plan.enabled_agents


def test_heuristic_plan_skips_dependencies_without_manifests():
    from app.models import SourceFileContent

    files = [SourceFileContent(path="a.py", content="x=1", size_bytes=3)]
    plan = _heuristic_plan(files)
    assert PlanAgentDecision.DEPENDENCIES not in plan.enabled_agents


def test_planner_agent_mock_uses_heuristic(mock_provider, sample_files_fixture):
    agent = PlannerAgent(mock_provider)
    plan = agent.run(sample_files_fixture)
    assert isinstance(plan, Plan)
    assert len(plan.enabled_agents) >= 3
    assert plan.focus_files  # non-empty focus list


# --------------------------------------------------------------------- #
# Full pipeline (mock provider + stubbed GitHub)
# --------------------------------------------------------------------- #
def test_pipeline_produces_report(service, tmp_path):
    out = service.execute("demo", "repo")
    assert out.report.repository == "demo/repo"
    assert out.report.summary.total_findings > 0

    # Security scanner must have caught the hardcoded credential.
    security = [f for f in out.report.findings if f.category == Category.SECURITY]
    assert any("credential" in f.title.lower() or "secret" in f.title.lower() for f in security)

    # AI vs scanner provenance: mock-mode findings are scanner/heuristic.
    for f in out.report.findings:
        assert f.detection_source in (DetectionSource.SCANNER, DetectionSource.HEURISTIC)

    # The markdown report was written to the configured reports dir.
    assert out.markdown_path
    assert out.markdown_path.endswith(".md")
    content = open(out.markdown_path, encoding="utf-8").read()
    assert "# GitShield Report" in content

    # The report was persisted.
    stored = service.reports.get(out.report.id)
    assert stored is not None
    assert stored["repository"] == "demo/repo"


def test_pipeline_is_read_only(service, monkeypatch):
    """The pipeline must never attempt writes to GitHub."""
    from app.github_integration import GitHubAPIError

    def boom(*a, **k):
        raise GitHubAPIError("write attempted")

    # None of the write methods exist on the client; ensure execute works
    # without touching them by patching a would-be POST to fail loudly.
    stub = service.github
    monkeypatch.setattr(stub, "push", boom, raising=False)
    out = service.execute("demo", "repo")
    assert out.report.summary.total_findings > 0


# --------------------------------------------------------------------- #
# Analysis API
# --------------------------------------------------------------------- #
def test_analysis_start_and_poll(client, service):
    r = client.post("/analysis/start", json={"owner": "demo", "name": "repo", "wait": True})
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "completed"
    assert body["report_id"]

    # Poll the same run.
    r2 = client.get(f"/analysis/{body['id']}")
    assert r2.status_code == 200
    assert r2.json()["status"] == "completed"


def test_analysis_start_invalid_branch(client):
    r = client.post("/analysis/start", json={"owner": "demo", "name": "repo", "branch": "../main"})
    assert r.status_code == 422


def test_analysis_unknown_id_404(client):
    r = client.get("/analysis/does-not-exist")
    assert r.status_code == 404


def test_reports_list_and_get(client, service):
    out = service.execute("demo", "repo")
    r = client.get("/reports")
    assert r.status_code == 200
    ids = [row["id"] for row in r.json()]
    assert out.report.id in ids

    r2 = client.get(f"/reports/{out.report.id}")
    assert r2.status_code == 200
    body = r2.json()
    assert body["repository"] == "demo/repo"
    assert body["findings"]
    assert body["summary"]["total_findings"] == len(body["findings"])


def test_report_unknown_id_404(client):
    r = client.get("/reports/nope")
    assert r.status_code == 404
