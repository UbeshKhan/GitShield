"""Deterministic static-analysis rules (bug + quality patterns).

Rules are intentionally conservative: each produces a real Finding with
concrete evidence, file path, and line number. No invented data.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..models import Category, DetectionSource, Finding, Severity, SourceFileContent

_MAX_FINDINGS_PER_FILE = 25


@dataclass(frozen=True)
class _Rule:
    name: str
    pattern: str
    severity: Severity
    category: Category
    title: str
    explanation: str
    suggested_fix: str
    languages: tuple[str, ...] = ()
    path_contains: tuple[str, ...] = ()
    path_excludes: tuple[str, ...] = ()
    confidence: float = 0.7


BUG_RULES: Sequence[_Rule] = (
    _Rule(
        "bare_except",
        r"^\s*except\s*:",
        Severity.MEDIUM,
        Category.BUG,
        "Bare except clause swallows all exceptions",
        "`except:` catches BaseException including KeyboardInterrupt and "
        "SystemExit, hiding real bugs and making the failure mode silent.",
        "Catch specific exceptions instead, e.g. `except ValueError:`.",
        ("python",),
        confidence=0.85,
    ),
    _Rule(
        "swallow_exception",
        r"^\s*except\b[^:]*:\s*(pass|#.*)?$",
        Severity.MEDIUM,
        Category.BUG,
        "Exception handler swallows the error (bare pass or comment)",
        "An except block whose only statement is `pass` or a comment hides "
        "the error and can leave the program in an inconsistent state.",
        "Handle the exception or re-raise it after logging; never silently discard it.",
        ("python",),
        confidence=0.80,
    ),
    _Rule(
        "eval_usage",
        r"\beval\s*\(",
        Severity.HIGH,
        Category.BUG,
        "Use of eval() on dynamic data",
        "`eval()` executes arbitrary expressions; when any input is user-"
        "controlled it is a code-injection vector and a source of runtime "
        "failures.",
        "Replace with an explicit parser (json.loads, ast.literal_eval, or a mapping).",
        ("python", "javascript"),
        confidence=0.75,
    ),
    _Rule(
        "exec_usage",
        r"\bexec\s*\(",
        Severity.HIGH,
        Category.BUG,
        "Use of exec() on dynamic code",
        "`exec()` runs arbitrary code in the current scope; any dynamic "
        "input makes this unsafe and unpredictable.",
        "Remove dynamic code execution; use a declarative configuration instead.",
        ("python", "javascript"),
        confidence=0.80,
    ),
    _Rule(
        "mutable_default",
        r"^\s*def\s+\w+\s*\([^)]*=\s*([\[\{])",
        Severity.MEDIUM,
        Category.BUG,
        "Mutable default argument",
        "Default values are evaluated once at definition time; lists/dicts "
        "shared across calls accumulate state and cause subtle bugs.",
        "Use `None` as the default and create the container inside the function body.",
        ("python",),
        confidence=0.95,
    ),
    _Rule(
        "none_identity",
        r"\w+\s*==\s*None\b",
        Severity.LOW,
        Category.BUG,
        "Comparison to None with ==",
        "`x == None` can behave unexpectedly with custom `__eq__`; "
        "identity is the correct check for None.",
        "Use `x is None` (or `is not None`).",
        ("python",),
        confidence=0.70,
    ),
    _Rule(
        "float_equality",
        r"\w+\s*==\s*\d+\.\d+",
        Severity.LOW,
        Category.BUG,
        "Exact equality comparison with a float literal",
        "Floating-point numbers are imprecise; `==` against a decimal "
        "literal is a common source of off-by-epsilon failures.",
        "Compare with a tolerance, e.g. `abs(a - b) < 1e-9`, or use math.isclose().",
        ("python", "javascript", "go", "rust", "java", "c", "cpp", "csharp"),
        confidence=0.65,
    ),
    _Rule(
        "loose_equality_js",
        r"[^=!<>]==[^=]",
        Severity.MEDIUM,
        Category.BUG,
        "Loose equality (==) in JavaScript/TypeScript",
        "`==` performs type coercion which causes surprising comparisons " "in JS/TS code.",
        "Use strict equality `===` / `!==`.",
        ("javascript", "typescript"),
        confidence=0.90,
    ),
    _Rule(
        "assert_in_prod",
        r"^\s*assert\s+",
        Severity.LOW,
        Category.BUG,
        "assert used outside tests",
        "Assertions are removed when Python runs with -O and should not be "
        "used for runtime validation in production code.",
        "Raise an explicit exception instead of assert in production paths.",
        ("python",),
        path_excludes=("test",),
        confidence=0.85,
    ),
    _Rule(
        "subprocess_no_check",
        r"\bsubprocess\.(run|call)\s*\(",
        Severity.MEDIUM,
        Category.BUG,
        "subprocess call without check=True",
        "subprocess.run/call without `check=True` will not raise on a "
        "non-zero exit code. If the return value is not inspected, "
        "failures are silently swallowed.",
        "Add `check=True` to subprocess.run(), or explicitly check "
        "result.returncode after subprocess.call().",
        ("python",),
        confidence=0.65,
    ),
)

QUALITY_RULES: Sequence[_Rule] = (
    _Rule(
        "debug_print",
        r"^\s*print\s*\(",
        Severity.INFO,
        Category.QUALITY,
        "Debug print() statement left in code",
        "Console output in library or service code is usually leftover "
        "debugging noise; it also becomes a channel for leaking data.",
        "Use the logging module; remove prints that are no longer needed.",
        ("python",),
        path_excludes=("test", "main", "cli", "scripts"),
        confidence=0.60,
    ),
    _Rule(
        "console_log",
        r"^\s*console\.(log|warn|info)\s*\(",
        Severity.INFO,
        Category.QUALITY,
        "console logging left in application code",
        "console.* statements usually indicate unfinished logging "
        "integration and leak context in production browsers.",
        "Replace with a structured logger.",
        ("javascript", "typescript"),
        confidence=0.70,
    ),
    _Rule(
        "todo_marker",
        r"\b(TODO|FIXME|HACK|XXX)\b",
        Severity.INFO,
        Category.QUALITY,
        "Unresolved TODO/FIXME marker",
        "The marker indicates known-incomplete work that is easy to lose " "track of over time.",
        "Resolve the item or file a tracked issue and reference its ID.",
        confidence=0.90,
    ),
    _Rule(
        "long_line",
        r".{161,}",
        Severity.LOW,
        Category.QUALITY,
        "Line exceeds 160 characters",
        "Very long lines hurt readability and review quality.",
        "Split the statement or expression across multiple lines.",
        confidence=0.80,
    ),
    _Rule(
        "open_without_encoding",
        r"\bopen\s*\([^)]*\)",
        Severity.LOW,
        Category.QUALITY,
        "open() call without explicit encoding",
        "Omitting encoding makes file reads locale-dependent and a common "
        "source of cross-platform surprises.",
        "Pass `encoding='utf-8'` (or the correct encoding) to open().",
        ("python",),
        confidence=0.70,
    ),
    _Rule(
        "var_keyword",
        r"^\s*var\s+\w+",
        Severity.LOW,
        Category.QUALITY,
        "Use of var in JavaScript/TypeScript",
        "`var` has function scope and hoisting quirks that cause subtle " "bugs in modern JS.",
        "Use `let` or `const`.",
        ("javascript", "typescript"),
        confidence=0.90,
    ),
)


def _lang_for(path: str) -> str:
    ext = path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""
    return {
        "py": "python",
        "pyi": "python",
        "js": "javascript",
        "jsx": "javascript",
        "mjs": "javascript",
        "ts": "typescript",
        "tsx": "typescript",
        "go": "go",
        "rs": "rust",
        "rb": "ruby",
        "php": "php",
        "java": "java",
        "kt": "kotlin",
        "scala": "scala",
        "swift": "swift",
        "c": "c",
        "cpp": "cpp",
        "h": "cpp",
        "cc": "cpp",
        "cs": "csharp",
        "sh": "shell",
        "ps1": "powershell",
        "lua": "lua",
    }.get(ext, "generic")


def _matches(rule: _Rule, path: str, lang: str, line: str) -> bool:
    if rule.languages and lang not in rule.languages:
        return False
    low = path.lower()
    if any(p in low for p in rule.path_excludes) and not any(p in low for p in rule.path_contains):
        return False
    if rule.path_contains and not any(p in low for p in rule.path_contains):
        return False
    return re.search(rule.pattern, line) is not None


def _scan(
    files: Iterable[SourceFileContent],
    rules: Sequence[_Rule],
    *,
    dedupe_per_rule: bool = False,
) -> list[Finding]:
    findings: list[Finding] = []
    for f in files:
        lang = _lang_for(f.path)
        count = 0
        seen_rules: set[str] = set()
        lines = f.content.splitlines()
        for lineno, line in enumerate(lines, start=1):
            for rule in rules:
                if not _matches(rule, f.path, lang, line):
                    continue
                if dedupe_per_rule and rule.name in seen_rules:
                    continue
                evidence = line.strip()[:200]
                findings.append(
                    Finding(
                        title=f"{rule.title}",
                        description=rule.explanation,
                        severity=rule.severity,
                        category=rule.category,
                        file_path=f.path,
                        line_number=lineno,
                        evidence=evidence,
                        explanation=rule.explanation,
                        suggested_fix=rule.suggested_fix,
                        confidence=rule.confidence,
                        detection_source=DetectionSource.SCANNER,
                        extra={"rule": rule.name},
                    )
                )
                seen_rules.add(rule.name)
                count += 1
                if count >= _MAX_FINDINGS_PER_FILE:
                    break
            if count >= _MAX_FINDINGS_PER_FILE:
                break
    return findings


def scan_static(files: Iterable[SourceFileContent]) -> list[Finding]:
    """Run the bug-detection rules over the given files."""
    return _scan(files, BUG_RULES)


def scan_quality(files: Iterable[SourceFileContent]) -> list[Finding]:
    """Run the code-quality rules over the given files."""
    return _scan(files, QUALITY_RULES, dedupe_per_rule=True)


# --------------------------------------------------------------------- #
# Structured (line-independent) quality checks
# --------------------------------------------------------------------- #
def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip())


def _large_file(findings: list[Finding], f: SourceFileContent) -> None:
    n_lines = len(f.content.splitlines())
    if n_lines > 500:
        findings.append(
            Finding(
                title="Large source file",
                description=(
                    f"{f.path} has {n_lines} lines; large files are harder "
                    "to review and maintain."
                ),
                severity=Severity.LOW,
                category=Category.QUALITY,
                file_path=f.path,
                evidence=f"{n_lines} lines",
                explanation="Modules past ~500 lines usually mix several responsibilities.",
                suggested_fix="Split the module by responsibility (handlers, models, utilities).",
                confidence=0.8,
                detection_source=DetectionSource.SCANNER,
                extra={"rule": "large_file", "lines": n_lines},
            )
        )


def _duplicate_lines(files: Sequence[SourceFileContent]) -> list[Finding]:
    """Find identical non-trivial lines repeated across the repository."""
    from collections import Counter

    counter: Counter[str] = Counter()
    locations: dict[str, list[tuple[str, int]]] = {}
    for f in files:
        for lineno, line in enumerate(f.content.splitlines(), start=1):
            stripped = line.strip()
            if len(stripped) >= 40:
                counter[stripped] += 1
                locations.setdefault(stripped, []).append((f.path, lineno))
    findings: list[Finding] = []
    for line, c in counter.items():
        if c >= 3:
            locs = locations[line][:3]
            findings.append(
                Finding(
                    title="Possible code duplication",
                    description=(
                        f"A line appears in at least {c} places; identical "
                        "logic is likely duplicated."
                    ),
                    severity=Severity.MEDIUM,
                    category=Category.QUALITY,
                    file_path=locs[0][0],
                    line_number=locs[0][1],
                    evidence=line[:200],
                    explanation=(
                        f"Repeated occurrences: "
                        f"{', '.join(f'{p}:{n}' for p, n in locs)} "
                        f"(+{max(0, c - 3)} more)"
                    ),
                    suggested_fix="Extract the repeated logic into a shared helper function.",
                    confidence=0.55,
                    detection_source=DetectionSource.SCANNER,
                    extra={"rule": "duplicate_lines", "count": c},
                )
            )
    return findings


def _long_function(files: Sequence[SourceFileContent]) -> list[Finding]:
    """Find Python and JS/TS functions exceeding 50 lines."""
    findings: list[Finding] = []
    for f in files:
        lang = _lang_for(f.path)
        lines = f.content.splitlines()
        if lang == "python":
            func_re = re.compile(r"^(\s*)def\s+(\w+)\s*\(")
        elif lang in ("javascript", "typescript"):
            func_re = re.compile(
                r"^(\s*)(?:function\s+\w+\s*\(|(?:const|let|var)\s+[\w$]+\s*=\s*(?:async\s*)?\()"
            )
        else:
            continue

        i = 0
        while i < len(lines):
            m = func_re.match(lines[i])
            if not m:
                i += 1
                continue
            indent = len(m.group(1))
            start = i + 1
            j = start
            while j < len(lines):
                if lines[j].strip() and _indent_of(lines[j]) <= indent and j > start:
                    break
                j += 1
            n_lines = j - start
            if n_lines > 50:
                if lang == "python":
                    name = m.group(2)
                else:
                    name_match = re.search(r"(?:function|const|let|var)\s+(\w+)", lines[i])
                    name = name_match.group(1) if name_match else "anonymous"
                findings.append(
                    Finding(
                        title="Long function",
                        description=f"Function '{name}' is {n_lines} lines long.",
                        severity=Severity.LOW,
                        category=Category.QUALITY,
                        file_path=f.path,
                        line_number=i + 1,
                        evidence=f"function '{name}' ({n_lines} lines)",
                        explanation=(
                            "Functions over 50 lines are harder to understand, "
                            "test, and maintain."
                        ),
                        suggested_fix="Break the function into smaller focused helpers.",
                        confidence=0.75,
                        detection_source=DetectionSource.SCANNER,
                        extra={"rule": "long_function", "lines": n_lines},
                    )
                )
            i = max(j, i + 1)
    return findings


def _complexity(files: Sequence[SourceFileContent]) -> list[Finding]:
    """Approximate cyclomatic complexity for Python and JS/TS functions.

    Counts branch keywords (if/for/while/except/and/or/ternary) inside
    each function body. A heuristic, deliberately conservative.
    """
    findings: list[Finding] = []

    lang_configs: dict[str, dict] = {
        "python": {
            "func_re": re.compile(r"^(\s*)def\s+(\w+)\s*\("),
            "branch_words": (" if ", " elif ", " for ", " while ", " except ", " and ", " or "),
        },
        "javascript": {
            "func_re": re.compile(
                r"^(\s*)(?:function\s+\w+\s*\(|(?:const|let|var)\s+[\w$]+\s*=\s*(?:async\s*)?\()"
            ),
            "branch_words": (" if ", " for ", " while ", " catch ", " && ", " || ", " ? "),
        },
        "typescript": {
            "func_re": re.compile(
                r"^(\s*)(?:function\s+\w+\s*\(|(?:const|let|var)\s+[\w$]+\s*=\s*(?:async\s*)?\()"
            ),
            "branch_words": (" if ", " for ", " while ", " catch ", " && ", " || ", " ? "),
        },
    }

    for f in files:
        lang = _lang_for(f.path)
        config = lang_configs.get(lang)
        if config is None:
            continue

        func_re = config["func_re"]
        branch_words = config["branch_words"]
        lines = f.content.splitlines()
        i = 0
        while i < len(lines):
            m = func_re.match(lines[i])
            if not m:
                i += 1
                continue
            indent = len(m.group(1))
            start = i + 1
            j = start
            score = 1
            while j < len(lines):
                body_line = lines[j]
                if body_line.strip() and _indent_of(body_line) <= indent and j > start:
                    break
                score += sum(1 for w in branch_words if w in body_line)
                j += 1

            if score > 12:
                if lang == "python":
                    name = m.group(2)
                else:
                    name_match = re.search(r"(?:function|const|let|var)\s+(\w+)", lines[i])
                    name = name_match.group(1) if name_match else "anonymous"

                findings.append(
                    Finding(
                        title="High function complexity",
                        description=(
                            f"Function '{name}' has an approximate "
                            f"cyclomatic complexity of {score}."
                        ),
                        severity=Severity.MEDIUM,
                        category=Category.QUALITY,
                        file_path=f.path,
                        line_number=i + 1,
                        evidence=f"def {name}(...)  # complexity ≈ {score}",
                        explanation=(
                            "Highly branched functions are harder to test " "and reason about."
                        ),
                        suggested_fix=(
                            "Extract sub-functions or replace branching with " "data-driven lookup."
                        ),
                        confidence=0.6,
                        detection_source=DetectionSource.SCANNER,
                        extra={"rule": "complexity", "score": score},
                    )
                )
            i = max(j, i + 1)
    return findings


def scan_quality_extended(files: Sequence[SourceFileContent]) -> list[Finding]:
    """All quality findings: line rules + structural checks."""
    findings = _scan(files, QUALITY_RULES, dedupe_per_rule=True)
    for f in files:
        _large_file(findings, f)
    findings.extend(_duplicate_lines(files))
    findings.extend(_long_function(files))
    findings.extend(_complexity(files))
    return findings
