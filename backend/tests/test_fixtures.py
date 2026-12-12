"""Tests for the improved analysis engine using fixture files.

Verifies that the new and existing rules detect known bugs, security
issues, quality problems, and dependency vulnerabilities in the
intentionally vulnerable fixture files.
"""

from __future__ import annotations

from pathlib import Path

from app.analyzers.dependency_scanner import scan_dependencies
from app.analyzers.security_scanner import scan_security
from app.analyzers.static_analyzer import scan_quality_extended, scan_static
from app.models import Category, DetectionSource, Finding, Severity, SourceFileContent
from app.services.report_service import _risk_score, dedupe_and_prioritize

_FIXTURES = Path(__file__).parent / "fixtures"


def _read(path: str) -> SourceFileContent:
    p = _FIXTURES / path
    content = p.read_text(encoding="utf-8")
    return SourceFileContent(path=path, content=content, size_bytes=len(content))


# --------------------------------------------------------------------- #
# Python fixture: bug rules
# --------------------------------------------------------------------- #
def test_python_fixture_bugs():
    f = _read("vulnerable_python.py")
    findings = scan_static([f])
    rules = {x.extra.get("rule") for x in findings}

    # mutable_default
    assert "mutable_default" in rules
    # bare_except
    assert "bare_except" in rules
    # subprocess_no_check
    assert "subprocess_no_check" in rules
    # float_equality
    assert "float_equality" in rules
    # assert_in_prod
    assert "assert_in_prod" in rules
    # swallow_exception (bare except + pass)
    assert "swallow_exception" in rules


def test_python_fixture_no_unbounded_recursion():
    """The old false-positive unbounded_recursion rule must be gone."""
    f = _read("vulnerable_python.py")
    findings = scan_static([f])
    rules = {x.extra.get("rule") for x in findings}
    assert "unbounded_recursion" not in rules


def test_python_fixture_confidence_per_rule():
    """Each rule now carries its own calibrated confidence value."""
    f = _read("vulnerable_python.py")
    findings = scan_static([f])
    by_rule: dict[str, float] = {}
    for x in findings:
        rule = x.extra.get("rule")
        if rule:
            by_rule[rule] = x.confidence

    # mutable_default should have the highest confidence
    assert by_rule.get("mutable_default", 0) >= 0.95
    # subprocess_no_check should have lower confidence
    assert by_rule.get("subprocess_no_check", 0) < 0.70


# --------------------------------------------------------------------- #
# Python fixture: security rules
# --------------------------------------------------------------------- #
def test_python_fixture_security():
    f = _read("vulnerable_python.py")
    findings = scan_security([f])
    rules = {x.extra.get("rule") for x in findings}

    # hardcoded_credential
    assert "hardcoded_credential" in rules
    # os_system
    assert "os_system" in rules
    # unsafe_deserialization
    assert "unsafe_deserialization" in rules
    # insecure_random
    assert "insecure_random" in rules
    # weak_hash
    assert "weak_hash" in rules
    # ssrf_variable_url (requests.get(url))
    assert "ssrf_variable_url" in rules
    # insecure_temp (tempfile.mktemp)
    assert "insecure_temp" in rules
    # xxe_parse (ET.fromstring)
    assert "xxe_parse" in rules
    # ecb_mode
    assert "ecb_mode" in rules


def test_python_fixture_security_confidence():
    """Security findings carry per-rule confidence."""
    f = _read("vulnerable_python.py")
    findings = scan_security([f])
    for x in findings:
        # All scanner findings must have a confidence in [0, 1]
        assert 0.0 <= x.confidence <= 1.0
        # The insecure_temp rule should have high confidence
        if x.extra.get("rule") == "insecure_temp":
            assert x.confidence >= 0.85


# --------------------------------------------------------------------- #
# Python fixture: quality rules
# --------------------------------------------------------------------- #
def test_python_fixture_quality():
    f = _read("vulnerable_python.py")
    findings = scan_quality_extended([f])
    rules = {x.extra.get("rule") for x in findings}

    # debug_print
    assert "debug_print" in rules
    # todo_marker
    assert "todo_marker" in rules
    # long_function (long_process is >50 lines)
    assert "long_function" in rules


# --------------------------------------------------------------------- #
# JavaScript fixture: bug + security + quality
# --------------------------------------------------------------------- #
def test_js_fixture_bugs():
    f = _read("vulnerable_js.js")
    findings = scan_static([f])
    rules = {x.extra.get("rule") for x in findings}

    # loose_equality_js (==)
    assert "loose_equality_js" in rules
    # eval_usage
    assert "eval_usage" in rules


def test_js_fixture_security():
    f = _read("vulnerable_js.js")
    findings = scan_security([f])
    rules = {x.extra.get("rule") for x in findings}

    # eval_exec
    assert "eval_exec" in rules
    # weak_hash (sha1 via crypto.createHash)
    assert "weak_hash" in rules


def test_js_fixture_quality():
    f = _read("vulnerable_js.js")
    findings = scan_quality_extended([f])
    rules = {x.extra.get("rule") for x in findings}

    # var_keyword
    assert "var_keyword" in rules
    # console_log
    assert "console_log" in rules
    # todo_marker
    assert "todo_marker" in rules
    # long_function (longHandler is >50 lines)
    assert "long_function" in rules


# --------------------------------------------------------------------- #
# Dependency fixtures: Python
# --------------------------------------------------------------------- #
def test_requirements_old_triggers_kb():
    f = _read("requirements.txt")
    findings = scan_dependencies([f])
    kb_rules = [x for x in findings if x.extra.get("rule") == "advisory_kb"]

    # requests==2.4.1 < 2.20.0
    assert any("requests" in x.title for x in kb_rules)
    # pyyaml==5.1 < 5.4
    assert any("pyyaml" in x.title for x in kb_rules)
    # flask==2.0.0 < 2.2.5
    assert any("flask" in x.title for x in kb_rules)
    # django==2.2.0 < 3.0.13
    assert any("django" in x.title for x in kb_rules)
    # numpy==1.20.0 < 1.22.0
    assert any("numpy" in x.title for x in kb_rules)


def test_requirements_unpinned():
    f = _read("requirements_old.txt")
    findings = scan_dependencies([f])
    unpinned = [x for x in findings if x.extra.get("rule") == "unpinned_dependency"]
    # All lines in the fixture use ==, so no unpinned findings expected
    assert len(unpinned) == 0


# --------------------------------------------------------------------- #
# Dependency fixtures: npm
# --------------------------------------------------------------------- #
def test_package_json_vuln_triggers_kb():
    f = _read("package.json")
    findings = scan_dependencies([f])
    kb_rules = [x for x in findings if x.extra.get("rule") == "advisory_kb"]

    # lodash 4.17.20 < 4.17.21
    assert any("lodash" in x.title for x in kb_rules)
    # axios 0.19.0 < 0.21.1
    assert any("axios" in x.title for x in kb_rules)
    # express 4.17.0 < 4.18.2
    assert any("express" in x.title for x in kb_rules)
    # minimist 1.2.5 < 1.2.6
    assert any("minimist" in x.title for x in kb_rules)


def test_package_json_unpinned_wildcard():
    f = _read("package.json")
    findings = scan_dependencies([f])
    unpinned = [x for x in findings if x.extra.get("rule") == "unpinned_dependency"]
    # react uses "*"
    assert any("react" in x.title for x in unpinned)


# --------------------------------------------------------------------- #
# Cargo fixture
# --------------------------------------------------------------------- #
def test_cargo_vuln_parsed():
    f = _read("cargo_vuln.toml")
    findings = scan_dependencies([f])
    # The standard "version" = "x.y.z" form should be parsed.
    # reqwest 0.10.0 is not in the KB, so no KB hit expected,
    # but the parser must not crash and should flag unpinned deps if any.
    # tokio uses inline-table with version, so no unpinned finding.
    # All deps have versions, so we expect no findings or only KB hits.
    assert isinstance(findings, list)


# --------------------------------------------------------------------- #
# Risk score
# --------------------------------------------------------------------- #
def test_risk_score_empty():
    assert _risk_score([]) == 0


def test_risk_score_single_critical():
    f = Finding(title="x", severity=Severity.CRITICAL, category=Category.SECURITY)
    assert _risk_score([f]) == 10


def test_risk_score_capped_at_100():
    findings = [Finding(title=f"f{i}", severity=Severity.CRITICAL) for i in range(20)]
    assert _risk_score(findings) == 100


def test_risk_score_mixed():
    findings = [
        Finding(title="c", severity=Severity.CRITICAL),
        Finding(title="h", severity=Severity.HIGH),
        Finding(title="m", severity=Severity.MEDIUM),
        Finding(title="l", severity=Severity.LOW),
    ]
    # 10 + 5 + 2 + 0.5 = 17.5 → round → 18
    assert _risk_score(findings) == 18


# --------------------------------------------------------------------- #
# Deduplication: scanner + AI same rule + file
# --------------------------------------------------------------------- #
def test_dedupe_merges_scanner_and_ai_for_same_rule():
    scanner = Finding(
        title="Hardcoded credential",
        severity=Severity.HIGH,
        category=Category.SECURITY,
        file_path="a.py",
        line_number=5,
        confidence=0.85,
        detection_source=DetectionSource.SCANNER,
        extra={"rule": "hardcoded_credential"},
    )
    ai = Finding(
        title="Hardcoded credential",
        severity=Severity.HIGH,
        category=Category.SECURITY,
        file_path="a.py",
        line_number=5,
        confidence=0.70,
        detection_source=DetectionSource.AI,
        extra={"rule": "hardcoded_credential"},
    )
    merged = dedupe_and_prioritize([scanner, ai])
    # Should be merged into one finding
    assert len(merged) == 1
    # Keep the higher-confidence (scanner) variant
    assert merged[0].detection_source == DetectionSource.SCANNER
    assert merged[0].extra.get("also_detected_by") == "ai"


# --------------------------------------------------------------------- #
# markdown_path fix
# --------------------------------------------------------------------- #
def test_report_markdown_path_populated(client, service, db):
    """GET /reports/{id} must return a non-null markdown_path."""
    out = service.execute("demo", "repo")
    report_id = out.report.id
    # The report was saved; verify the DB has the path.
    row = db.get_report(report_id)
    assert row is not None
    assert row.get("markdown_path") is not None

    # Fetch via the API
    r = client.get(f"/reports/{report_id}")
    assert r.status_code == 200
    body = r.json()
    assert (
        body.get("markdown_path") is not None
    ), f"markdown_path should be set, got: {body.get('markdown_path')}"


# --------------------------------------------------------------------- #
# New security rules: verify they don't false-positive on clean code
# --------------------------------------------------------------------- #
def test_clean_code_no_false_positives():
    """A clean Python file should produce zero security findings."""
    clean = SourceFileContent(
        path="clean.py",
        content=(
            "import requests\n"
            "\n"
            "def fetch(url: str) -> str:\n"
            '    resp = requests.get("https://api.example.com/data")\n'
            "    return resp.text\n"
        ),
        size_bytes=100,
        language="python",
    )
    findings = scan_security([clean])
    # No findings expected from clean code
    assert len(findings) == 0


def test_subprocess_no_check_fires():
    f = SourceFileContent(
        path="runner.py",
        content=("import subprocess\n" "\n" "def run(cmd):\n" "    return subprocess.run(cmd)\n"),
        size_bytes=50,
        language="python",
    )
    findings = scan_static([f])
    rules = {x.extra.get("rule") for x in findings}
    assert "subprocess_no_check" in rules
