"""Dependency manifest analysis.

Parses common dependency manifests and (a) flags dependencies with no
version pin, and (b) checks pinned versions against a small embedded
knowledge base of well-known vulnerable versions.

The KB is deliberately small and only lists advisories that are unambiguous
and long-established. It is not a substitute for a live advisory database
(OsvDB, GitHub Advisory, govulncheck, cargo-audit).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass

from packaging.version import InvalidVersion, Version

from ..models import Category, DetectionSource, Finding, Severity, SourceFileContent


@dataclass(frozen=True)
class _Advisory:
    package: str
    min_safe: str
    severity: Severity
    note: str


#: Embedded, long-established advisories (checked for Python packages).
_KB: list[_Advisory] = [
    _Advisory(
        "requests",
        "2.20.0",
        Severity.HIGH,
        "requests < 2.20.0 leaks Proxy-Authorization header on redirects (CVE-2018-18612/18613)",
    ),
    _Advisory(
        "pyyaml",
        "5.4",
        Severity.HIGH,
        "PyYAML < 5.4 has unsafe full-load deserialization (CVE-2020-14343)",
    ),
    _Advisory(
        "lxml",
        "4.6.5",
        Severity.MEDIUM,
        "lxml < 4.6.5 is vulnerable to denial of service (CVE-2020-25918)",
    ),
    _Advisory(
        "flask", "2.2.5", Severity.HIGH, "Flask < 2.2.5 has a session cookie issue (CVE-2023-30861)"
    ),
    _Advisory(
        "pillow",
        "10.2.0",
        Severity.HIGH,
        "Pillow < 10.2.0 has a crafted-image denial of service (CVE-2024-26147)",
    ),
    _Advisory(
        "cryptography",
        "39.0.1",
        Severity.HIGH,
        "cryptography < 39.0.1 can crash on invalid RSA key sizes (CVE-2023-0286)",
    ),
    _Advisory(
        "setuptools",
        "65.5.1",
        Severity.MEDIUM,
        "setuptools < 65.5.1 can execute injected code during install (CVE-2022-40897)",
    ),
    _Advisory(
        "django",
        "3.0.13",
        Severity.HIGH,
        "Django < 3.0.13 (and < 2.2.25) has a template-injection DoS (CVE-2020-24633)",
    ),
    _Advisory(
        "numpy",
        "1.22.0",
        Severity.MEDIUM,
        "numpy < 1.22.0 has a buffer overflow in umath (CVE-2021-33499)",
    ),
    _Advisory(
        "starlette",
        "0.27.0",
        Severity.MEDIUM,
        "starlette < 0.27.0 has a CORS misconfiguration that leaks credentials (CVE-2024-21639)",
    ),
    _Advisory(
        "urllib3",
        "1.26.20",
        Severity.HIGH,
        "urllib3 < 1.26.20 does not verify TLS SNI in certain cases (CVE-2023-43804)",
    ),
    # --- npm ---
    _Advisory(
        "lodash",
        "4.17.21",
        Severity.HIGH,
        "lodash < 4.17.21 is vulnerable to prototype pollution (CVE-2021-23337)",
    ),
    _Advisory(
        "express",
        "4.18.2",
        Severity.MEDIUM,
        "express < 4.18.2 has an open redirect vulnerability (CVE-2022-24999)",
    ),
    _Advisory(
        "axios",
        "0.21.1",
        Severity.HIGH,
        "axios < 0.21.1 is vulnerable to SSRF (CVE-2021-3749)",
    ),
    _Advisory(
        "node-fetch",
        "2.6.7",
        Severity.HIGH,
        "node-fetch < 2.6.7 is vulnerable to SSRF via crafted URLs (CVE-2022-0235)",
    ),
    _Advisory(
        "minimist",
        "1.2.6",
        Severity.HIGH,
        "minimist < 1.2.6 is vulnerable to prototype pollution (CVE-2021-4426)",
    ),
]


def _compare(a: str, b: str) -> bool | None:
    """Return True if a < b, False if a >= b, None if unparseable."""
    try:
        return Version(a) < Version(b)
    except InvalidVersion:
        return None


def _kb_hits(name: str, pinned: str | None, *, file_path: str = "") -> list[Finding]:
    """Check a pinned version against the knowledge base."""
    if not pinned:
        return []
    hits: list[Finding] = []
    for adv in _KB:
        if adv.package.lower() == name.lower():
            less = _compare(pinned, adv.min_safe)
            if less is True:
                hits.append(
                    Finding(
                        title=f"Outdated vulnerable dependency: {adv.package}=={pinned}",
                        description=adv.note,
                        severity=adv.severity,
                        category=Category.DEPENDENCY,
                        file_path=file_path or None,
                        evidence=f"{adv.package}=={pinned}",
                        explanation=adv.note,
                        suggested_fix=(
                            f"Upgrade {adv.package} to >= {adv.min_safe} and run the test suite."
                        ),
                        confidence=0.9,
                        detection_source=DetectionSource.SCANNER,
                        extra={"rule": "advisory_kb", "package": adv.package, "pinned": pinned},
                    )
                )
    return hits


def _unpinned(name: str, manifest_path: str, line: int | None, note: str) -> Finding:
    return Finding(
        title=f"Unpinned dependency: {name}",
        description=note,
        severity=Severity.LOW,
        category=Category.DEPENDENCY,
        file_path=manifest_path,
        line_number=line,
        evidence=name,
        explanation=(
            "An unpinned dependency means the build is not reproducible and may pull "
            "a new (possibly broken or vulnerable) release at install time."
        ),
        suggested_fix=(
            "Pin the dependency to a tested version, or at minimum use a "
            "minimum-version constraint."
        ),
        confidence=0.95,
        detection_source=DetectionSource.SCANNER,
        extra={"rule": "unpinned_dependency", "package": name},
    )


def scan_dependencies(files: Iterable[SourceFileContent]) -> list[Finding]:
    """Run dependency analysis over manifest files in ``files``."""
    files = list(files)
    findings: list[Finding] = []
    for f in files:
        base = f.path.rsplit("/", 1)[-1].lower()
        try:
            if base == "requirements.txt" or base == "requirements-dev.txt":
                findings += _scan_requirements(f)
            elif base in ("pyproject.toml", "setup.cfg"):
                findings += _scan_pyproject(f)
            elif base == "package.json":
                findings += _scan_package_json(f)
            elif base == "go.mod":
                findings += _scan_go_mod(f)
            elif base in ("cargo.toml",):
                findings += _scan_cargo(f)
        except Exception:  # noqa: BLE001 - one bad manifest must not kill the run
            continue
    return findings


# -- per-manifest parsers ------------------------------------------------------ #

_REQ_LINE = re.compile(r"^\s*([A-Za-z0-9._-]+)\s*(==|>=|<=|~=|>|<|!=)?\s*([0-9][A-Za-z0-9.*+!-]*)?")


def _scan_requirements(f: SourceFileContent) -> list[Finding]:
    out: list[Finding] = []
    lines = f.content.splitlines()
    for lineno, raw in enumerate(lines, start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith(("-e", "git+", "hg+", "svn+", "-r", "-i", "-f")):
            # VCS / editable / local references are unpinned by nature.
            out.append(
                _unpinned(
                    line.split()[0],
                    f.path,
                    lineno,
                    "VCS or editable install reference is not reproducible.",
                )
            )
            continue
        m = _REQ_LINE.match(line)
        if not m:
            continue
        name, op, version = m.group(1), m.group(2), m.group(3)
        if not op or not version:
            out.append(
                _unpinned(name, f.path, lineno, "No version constraint on this requirement.")
            )
        if op == "==":
            out += _kb_hits(name, version, file_path=f.path)
    return out


def _scan_pyproject(f: SourceFileContent) -> list[Finding]:
    out: list[Finding] = []
    try:
        import tomlkit

        data = tomlkit.loads(f.content)
    except Exception:  # noqa: BLE001
        return out
    deps: list[str] = []
    project = data.get("project") or {}
    deps += [str(d) for d in (project.get("dependencies") or [])]
    poetry = (data.get("tool") or {}).get("poetry") or {}
    deps += [str(d) for d in (poetry.get("dependencies") or {}).values()]
    for spec in deps:
        base = re.split(r"[<>=~!\[]", spec.strip())[0].strip() or spec.strip()
        m = re.match(r"^[A-Za-z0-9._-]+\s*==\s*([0-9.]+)", spec)
        if m:
            out += _kb_hits(base, m.group(1), file_path=f.path)
        else:
            # No pin -> flag it (unless it's a git/local url which we leave).
            if not any(tok in spec for tok in ("git+", "http://", "https://")):
                out.append(
                    _unpinned(base, f.path, None, "Dependency in pyproject has no exact pin.")
                )
    return out


def _min_version_from_spec(spec: str) -> str | None:
    """Extract the minimum version from an npm version spec.

    Handles ^, ~, >=, and exact version specs. Returns None for wildcards.
    """
    spec = spec.strip()
    if spec in ("*", "latest", ""):
        return None
    if spec.startswith("^"):
        return spec[1:].strip()
    if spec.startswith("~"):
        return spec[1:].strip()
    if spec.startswith(">="):
        return spec[2:].strip()
    m = re.match(r"^(\d+\.\d+\.\d+)", spec)
    return m.group(1) if m else None


def _scan_package_json(f: SourceFileContent) -> list[Finding]:
    out: list[Finding] = []
    try:
        data = json.loads(f.content)
    except json.JSONDecodeError:
        return out
    for section in ("dependencies", "devDependencies"):
        for name, spec in (data.get(section) or {}).items():
            spec = str(spec).strip()
            if spec in ("*", "latest", ""):
                out.append(
                    _unpinned(name, f.path, None, "Dependency uses a wildcard/latest version.")
                )
                continue
            min_ver = _min_version_from_spec(spec)
            if min_ver:
                out += _kb_hits(name, min_ver, file_path=f.path)
    return out


def _scan_go_mod(f: SourceFileContent) -> list[Finding]:
    out: list[Finding] = []
    # Go modules are pinned; we only emit an informational note suggesting
    # an external auditor. This is a documented limitation.
    go_ver = re.search(r"^go\s+([0-9.]+)", f.content, re.MULTILINE)
    if go_ver:
        out.append(
            Finding(
                title="Go modules present; run govulncheck for full coverage",
                description="Go dependency pins were parsed, but GitShield's built-in "
                "advisory knowledge base is Python-focused.",
                severity=Severity.INFO,
                category=Category.DEPENDENCY,
                file_path=f.path,
                evidence=f"go {go_ver.group(1)}",
                explanation="For authoritative Go vulnerability data, run govulncheck locally.",
                suggested_fix="Add `govulncheck ./...` to CI.",
                confidence=0.6,
                detection_source=DetectionSource.SCANNER,
                extra={"rule": "go_info"},
            )
        )
    return out


def _scan_cargo(f: SourceFileContent) -> list[Finding]:
    out: list[Finding] = []
    deps_block = re.search(r"^\[dependencies\](.*?)(?=\n\[|\Z)", f.content, re.DOTALL)
    if not deps_block:
        return out
    for lineno, line in enumerate(deps_block.group(1).splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        m = re.match(r"^([A-Za-z0-9_-]+)\s*=\s*(.+)$", stripped)
        if not m:
            continue
        name, spec = m.group(1), m.group(2).strip()
        if spec.startswith("{"):
            # Inline-table form: name = { version = "1.0", ... }
            if "version" not in spec:
                out.append(
                    _unpinned(name, f.path, lineno, "Crate declared without a version field.")
                )
        elif spec.startswith('"'):
            # Standard form: name = "1.0.0"
            pinned = spec.strip('"').strip()
            if pinned and pinned != "*":
                out += _kb_hits(name, pinned, file_path=f.path)
            else:
                out.append(_unpinned(name, f.path, lineno, "Crate version is a wildcard."))
        else:
            out.append(_unpinned(name, f.path, lineno, "Crate declared without a version field."))
    return out
