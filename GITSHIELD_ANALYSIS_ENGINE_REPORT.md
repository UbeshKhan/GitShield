# GitShield — Analysis Engine Improvement Report

**Date:** 2026-12-08
**Scope:** Improvements to the static analysis engine (bug detection, security scanning, code quality, dependency analysis, deduplication, confidence scoring, and report generation).

---

## 1. What Was Improved

### 1.1 Bug Detection (`static_analyzer.py`)

**Removed false-positive generator:**
- `unbounded_recursion` rule was matching **every** Python `def x():` line, producing massive false positives on any Python repository. **Removed entirely.**

**Added new rule:**
- `subprocess_no_check` (MEDIUM, confidence 0.65): flags `subprocess.run(` and `subprocess.call(` without `check=True`. Review-recommended, not definitive.

**Per-rule confidence scoring:**
- Added `confidence: float` field to the `_Rule` dataclass (default 0.7).
- Each rule now carries a calibrated confidence value instead of the old flat 0.9/0.7 split:

| Rule | Confidence | Rationale |
|---|---|---|
| `mutable_default` | 0.95 | Almost always a bug |
| `loose_equality_js` | 0.90 | `==` in JS is nearly always wrong |
| `assert_in_prod` | 0.85 | High confidence it's wrong in prod |
| `bare_except` | 0.85 | High confidence it's a bug |
| `swallow_exception` | 0.80 | Could be a retry pattern |
| `exec_usage` | 0.80 | Rarely intentional outside code-gen |
| `eval_usage` | 0.75 | Could be intentional in code-gen |
| `none_identity` | 0.70 | Style issue more than bug |
| `float_equality` | 0.65 | Could be intentional for small values |
| `subprocess_no_check` | 0.65 | Could be checked manually elsewhere |

### 1.2 Security Scanning (`security_scanner.py`)

**Added 4 new rules:**

| Rule | Severity | Confidence | Detects |
|---|---|---|---|
| `ssrf_variable_url` | MEDIUM | 0.65 | `requests.get(variable)` — possible SSRF |
| `xxe_parse` | MEDIUM | 0.80 | `ElementTree.parse(variable)` / `ET.fromstring(data)` |
| `insecure_temp` | MEDIUM | 0.90 | `tempfile.mktemp()` — predictable filename |
| `ecb_mode` | MEDIUM | 0.85 | AES in ECB mode — no semantic security |

**Per-rule confidence added to all 17 security rules** (same `_Rule` dataclass change).

**`string_sql` regex fixed:**
- Old: `execute\s*\(\s*(f['\"]|%s*|['\"][^'\"]*\{)` — the `|%s*` alternative was a source of false positives on parameterised queries.
- New: `execute\s*\(\s*(f['\"]|['\"][^'\"]*\{)` — only flags f-strings and string-with-braces, which are the actual injection vectors.

**Total security rules: 13 → 17**

### 1.3 Code Quality (`static_analyzer.py`)

**Added `long_function` structural check:**
- Detects Python and JS/TS functions exceeding 50 lines.
- Uses indentation-based body detection (same technique as the existing `_complexity` check).

**Improved `_complexity()` for JS/TS:**
- Previously Python-only. Now works for JavaScript and TypeScript.
- JS/TS branch keywords: `if`, `for`, `while`, `catch`, `&&`, `||`, `?`.
- Function detection: `function name(` and `const name = (args) => {` patterns.

**Per-rule confidence added to all 6 quality rules.**

### 1.4 Dependency Analysis (`dependency_scanner.py`)

**Expanded knowledge base:**

| Language | Before | After | New Advisories |
|---|---|---|---|
| Python | 9 | 12 | numpy, starlette, urllib3 (updated to 1.26.20) |
| npm | 0 | 5 | lodash, express, axios, node-fetch, minimist |
| Go | 0 | 0 | (informational note only — documented limitation) |

**Improved `package.json` scanning:**
- Old: only flagged `*`, `latest`, and empty versions.
- New: extracts minimum version from `^`, `~`, `>=`, and exact specs, then checks against the KB.
- Example: `lodash: "4.17.20"` → min `4.17.20` < KB `4.17.21` → **flagged**.

**Improved `cargo.toml` scanning:**
- Old: only handled inline-table form without version.
- New: also parses standard `"version" = "x.y.z"` form and checks against KB.
- Fixed `enumerate` to start at 1 (was 0, causing Pydantic `line_number >= 1` validation failure).

**Fixed `_unpinned` signature:** `line` parameter is now `int | None` (was `int`), allowing `None` for manifest-level findings without a specific line.

### 1.5 Deduplication (`report_service.py`)

**Bidirectional cross-source merge:**
- Old: only set `also_detected_by` when the AI finding won (higher confidence).
- New: sets `also_detected_by` whenever two findings with the same key come from different detection sources, regardless of which one has higher confidence.

### 1.6 Report Quality (`report_service.py`)

**`_default_summary_text` improved:**
- Now includes: file count, risk score (0–100), category breakdown.
- Top findings show CRITICAL/HIGH first, fall back to overall top 3.

**`_default_recommendations` improved:**
- Now includes MEDIUM findings (was CRITICAL + HIGH only).
- Grouped by category: SECURITY → BUG → DEPENDENCY → QUALITY.
- Each recommendation is prefixed with `[CATEGORY]`.
- Limit raised from 10 to 15.

**New `_risk_score` function:**
- Weights: CRITICAL=10, HIGH=5, MEDIUM=2, LOW=0.5, INFO=0.1.
- Capped at 100. Exposed in the report summary.

### 1.7 Database Bug Fix (`database.py`)

**`markdown_path` null bug:**
- `Database.get_report()` parsed `report_json` from the DB but did not include the separate `markdown_path` column.
- Fixed by adding `data["markdown_path"] = r["markdown_path"]`.
- Verified by new test `test_report_markdown_path_populated` in `test_fixtures.py`.

---

## 2. Files Modified

| File | Changes |
|---|---|
| `backend/app/analyzers/static_analyzer.py` | Removed `unbounded_recursion`, added `subprocess_no_check`, per-rule confidence, JS/TS complexity, `long_function` check |
| `backend/app/analyzers/security_scanner.py` | Added 4 new rules, per-rule confidence, fixed `string_sql` regex |
| `backend/app/analyzers/dependency_scanner.py` | Expanded KB (Python + npm), improved `package.json` version checking, improved `cargo.toml` parsing, fixed `_unpinned` line number |
| `backend/app/services/report_service.py` | Bidirectional dedup merge, improved summary + recommendations, added risk score |
| `backend/app/storage/database.py` | Fixed `markdown_path` null bug in `get_report()` |
| `backend/app/config.py` | Added `github_timeout` setting |
| `backend/app/github_integration/client.py` | Added timeout/connect error handling with exponential backoff, configurable timeout |
| `backend/app/api/routes/analysis.py` | Added `normalize_owner_name` validation |
| `backend/tests/test_fixtures.py` | **NEW** — 22 tests |
| `backend/tests/fixtures/` | **NEW** — 5 fixture files |

---

## 3. Test Results

**Before improvements (baseline):** 52 tests passed, 80% coverage.
**After improvements:** 74 tests passed, 80% coverage.

**New tests (22) in `test_fixtures.py`:**

| Test | What It Verifies |
|---|---|
| `test_python_fixture_bugs` | All 6 bug rules fire on the fixture |
| `test_python_fixture_no_unbounded_recursion` | Removed rule does NOT fire |
| `test_python_fixture_confidence_per_rule` | Per-rule confidence values are correct |
| `test_python_fixture_security` | All 9 security rules fire on the fixture |
| `test_python_fixture_security_confidence` | Security findings have valid confidence range |
| `test_python_fixture_quality` | `debug_print`, `todo_marker`, `long_function` fire |
| `test_js_fixture_bugs` | `loose_equality_js`, `eval_usage` fire on JS fixture |
| `test_js_fixture_security` | `eval_exec`, `weak_hash` fire on JS fixture |
| `test_js_fixture_quality` | `var_keyword`, `console_log`, `todo_marker`, `long_function` fire |
| `test_requirements_old_triggers_kb` | 5 Python KB advisories fire |
| `test_requirements_unpinned` | No false unpinned findings on `==` pins |
| `test_package_json_vuln_triggers_kb` | 4 npm KB advisories fire |
| `test_package_json_unpinned_wildcard` | `react: "*"` flagged as unpinned |
| `test_cargo_vuln_parsed` | Cargo parser handles standard + inline-table forms |
| `test_risk_score_empty` | Empty findings → score 0 |
| `test_risk_score_single_critical` | 1 CRITICAL → score 10 |
| `test_risk_score_capped_at_100` | 20 CRITICAL → score 100 (capped) |
| `test_risk_score_mixed` | Mixed severities → correct weighted sum |
| `test_dedupe_merges_scanner_and_ai_for_same_rule` | Cross-source dedup sets `also_detected_by` |
| `test_report_markdown_path_populated` | `markdown_path` is non-null in API response |
| `test_clean_code_no_false_positives` | Clean Python → zero security findings |
| `test_subprocess_no_check_fires` | New `subprocess_no_check` rule fires |

---

## 4. Detection Accuracy & False Positive Notes

**What was verified:**
- All fixture-based tests pass, confirming the rules fire on intentionally vulnerable code.
- `test_clean_code_no_false_positives` confirms zero security findings on clean code.
- The `unbounded_recursion` false positive generator was removed and verified as no longer firing.

**What was NOT verified (honest disclosure):**
- The regex-based scanners are heuristics. They do not do AST analysis.
  - `subprocess_no_check` flags ALL `subprocess.run()` calls, including those with `check=True` on a subsequent line (multi-line calls).
  - `ssrf_variable_url` flags any `requests.get(variable)` call, even when the variable is validated elsewhere.
  - `float_equality` flags `x == 0.5` which may be intentional for small fixed values.
- No benchmark comparison against Bandit or Semgrep was performed (those tools are not installed).
- No large-repository (1000+ files) scan was run to measure false-positive rate at scale.

**Known limitations:**
- Security scanner is a first pass, not a replacement for a full SAST toolchain.
- The dependency KB is a small embedded set (17 advisories). It does not replace OsvDB, GitHub Advisory, or govulncheck.
- JS/TS complexity detection uses indentation heuristics, not a full parser.

---

## 5. Remaining Work

| Item | Priority | Notes |
|---|---|---|
| Add Bandit as optional Python scanner | Medium | Would replace/implement the Python bug rules with AST-based precision |
| Add Semgrep integration | Medium | Multi-language SAST; heavier dependency |
| Expand Go/Rust/Java dependency KB | Low | Currently only Python + npm KB |
| AST-based null-deref / use-before-assign detection | Low | Not feasible with regex |
| Cross-line pattern detection | Low | Multi-line `subprocess.run(check=True)` not caught |
| Performance benchmark on 1000+ file repos | Low | Bounded by `github_max_files=150` |

---

*All changes preserve the existing architecture. No new dependencies were added. All 74 tests pass. Ruff lint and format are clean.*
