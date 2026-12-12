"""JavaScript / TypeScript source symbol extractor.

Uses regex-based extraction — no external parser dependency. Handles:
- ``import`` / ``require`` statements
- ``function`` declarations (named and arrow)
- ``class`` declarations
- Method definitions inside classes
- Function call references

Limitations (documented):
- Does not resolve complex module re-exports.
- Arrow functions assigned to variables are detected by pattern, not by AST.
- TypeScript type annotations are ignored.
"""

from __future__ import annotations

import logging
import re

from .models import (
    ClassSymbol,
    FileSymbols,
    FunctionSymbol,
    ImportSymbol,
    VariableSymbol,
)

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------ #
# Regex patterns (single-line raw strings to avoid triple-quote issues)
# ------------------------------------------------------------------ #

_RE_IMPORT = re.compile(
    r"^\s*import\s+(?:type\s+)?(?:(?P<default>[\w$]+)\s*,\s*)?(?:(?:\*\s+as\s+(?P<ns>[\w$]+))|(?:\{(?P<named>.*?)\}))?\s*from\s+['\"](?P<module>.*?)['\"];?",
    re.MULTILINE,
)

_RE_REQUIRE = re.compile(
    r"^\s*(?:const\s+)?(?P<name>[\w$]+)\s*=\s*require\(['\"](?P<module>.*?)['\"]\)",
    re.MULTILINE,
)

_RE_FUNC_DECL = re.compile(
    r"^\s*(?:export\s+)?(?P<async>async\s+)?function\s+(?P<name>[\w$]+)\s*\((?P<params>.*?)\)\s*\{?",
    re.MULTILINE,
)

_RE_ARROW_FUNC = re.compile(
    r"^\s*(?:const|let|var)\s+(?P<name>[\w$]+)\s*=\s*(?P<async>async\s*)?(?:\(\s*\)|\(\s*(?P<params>.*?)\s*\)|(?P<bare>[\w$]+))\s*=>\s*(?:\{|async\s*)?",
    re.MULTILINE,
)

_RE_CLASS = re.compile(
    r"^\s*(?:export\s+)?(?:abstract\s+)?class\s+(?P<name>[\w$]+)(?P<bases>\s+extends\s+[\w$.,\s]+)?\s*\{",
    re.MULTILINE,
)

_RE_METHOD = re.compile(
    r"^\s{2,}(?P<async>async\s+)?(?:static\s+)?(?P<name>[\w$]+)\s*\((?P<params>.*?)\)\s*(?::\s*[^{]+)?\s*\{",
    re.MULTILINE,
)

_RE_MODULE_CONST = re.compile(
    r"^\s*(?:const|let|var)\s+(?P<name>[\w$]+)\s*=\s*(?P<value>.*?);?\s*$",
    re.MULTILINE,
)

_RE_CALL = re.compile(r"(?P<caller>[\w$.]+)\s*\(\s*")


# ------------------------------------------------------------------ #
# Public API
# ------------------------------------------------------------------ #
def parse_js_symbols(path: str, source: str) -> FileSymbols:
    """Extract symbols from a JavaScript or TypeScript source file.

    Args:
        path: repository-relative file path.
        source: the full source text.

    Returns:
        A :class:`FileSymbols` populated with whatever the regex
        patterns could extract.
    """
    ext = path.rsplit(".", 1)[-1].lower() if "." in path else "js"
    lang = "typescript" if ext in ("ts", "tsx") else "javascript"
    fs = FileSymbols(path=path, language=lang)

    _extract_imports(source, fs)
    _extract_functions(source, fs)
    _extract_classes(source, fs)
    _extract_module_vars(source, fs)
    _extract_calls(source, fs)

    return fs


# ------------------------------------------------------------------ #
# Internal helpers
# ------------------------------------------------------------------ #
def _extract_imports(source: str, fs: FileSymbols) -> None:
    for m in _RE_IMPORT.finditer(source):
        line = source.count("\n", 0, m.start()) + 1
        module = m.group("module") or ""
        default = m.group("default")
        named = m.group("named")
        ns = m.group("ns")
        if default:
            fs.imports.append(ImportSymbol(module=module, names=(default,), line=line))
        if named:
            for name in re.split(r"\s*,\s*", named.strip()):
                name = name.split(" as ")[0].strip()
                if name:
                    fs.imports.append(ImportSymbol(module=module, names=(name,), line=line))
        if ns:
            fs.imports.append(ImportSymbol(module=module, names=(ns,), line=line))

    for m in _RE_REQUIRE.finditer(source):
        line = source.count("\n", 0, m.start()) + 1
        module = m.group("module") or ""
        fs.imports.append(
            ImportSymbol(
                module=module,
                names=(m.group("name"),),
                line=line,
            )
        )


def _count_brace_end(source: str, start_idx: int) -> int:
    """Find the line number of the closing brace matching the opening brace at start_idx."""
    depth = 0
    idx = start_idx
    while idx < len(source):
        c = source[idx]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return source.count("\n", 0, idx) + 1
        idx += 1
    return source.count("\n", 0, start_idx) + 1


def _extract_functions(source: str, fs: FileSymbols) -> None:
    for m in _RE_FUNC_DECL.finditer(source):
        line = source.count("\n", 0, m.start()) + 1
        end_line = _count_brace_end(source, m.end() - 1) if "}" in source[m.end() :] else line
        params_str = m.group("params") or ""
        params = tuple(
            p.strip().split(":")[0].split("=")[0].strip()
            for p in params_str.split(",")
            if p.strip()
        )
        fs.functions.append(
            FunctionSymbol(
                name=m.group("name"),
                start_line=line,
                end_line=end_line,
                params=params,
                is_async=bool(m.group("async")),
            )
        )

    for m in _RE_ARROW_FUNC.finditer(source):
        line = source.count("\n", 0, m.start()) + 1
        # Find the end of the arrow function body
        brace_idx = source.find("{", m.end())
        end_line = _count_brace_end(source, brace_idx) if brace_idx != -1 else line
        params_str = m.group("params") or ""
        if not params_str:
            bare = m.group("bare")
            if bare:
                params_str = bare
        params = tuple(
            p.strip().split(":")[0].split("=")[0].strip()
            for p in params_str.split(",")
            if p.strip()
        )
        fs.functions.append(
            FunctionSymbol(
                name=m.group("name"),
                start_line=line,
                end_line=end_line,
                params=params,
                is_async=bool(m.group("async")),
            )
        )


def _extract_classes(source: str, fs: FileSymbols) -> None:
    for m in _RE_CLASS.finditer(source):
        line = source.count("\n", 0, m.start()) + 1
        bases_str = m.group("bases") or ""
        bases = tuple(re.findall(r"[\w$]+", bases_str))
        # Extract methods within the class body (approximate: look for indented method decls)
        class_body_start = m.end()
        # Find the matching closing brace (crude: count braces)
        depth = 1
        idx = class_body_start
        while idx < len(source) and depth > 0:
            c = source[idx]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            idx += 1
        class_body = source[class_body_start:idx]
        methods = [mm.group("name") for mm in _RE_METHOD.finditer(class_body)]
        fs.classes.append(
            ClassSymbol(
                name=m.group("name"),
                start_line=line,
                end_line=source.count("\n", 0, idx) + 1,
                bases=bases,
                methods=tuple(methods),
            )
        )
        # Also record methods as functions for lookup
        for mm in _RE_METHOD.finditer(class_body):
            mline = line + source.count("\n", 0, class_body_start + mm.start())
            fs.functions.append(
                FunctionSymbol(
                    name=mm.group("name"),
                    start_line=mline,
                    end_line=mline,
                    parent_class=m.group("name"),
                )
            )


def _extract_module_vars(source: str, fs: FileSymbols) -> None:
    # Only top-level (no leading whitespace) module-level variables
    for m in _RE_MODULE_CONST.finditer(source):
        if m.group(0).startswith(" "):  # skip indented (non-top-level)
            continue
        line = source.count("\n", 0, m.start()) + 1
        fs.variables.append(VariableSymbol(name=m.group("name"), line=line))


def _extract_calls(source: str, fs: FileSymbols) -> None:
    """Find call references in the source."""
    local_names = {f.name for f in fs.functions} | {c.name for c in fs.classes}
    for m in _RE_CALL.finditer(source):
        callee = m.group("caller")
        line = source.count("\n", 0, m.start()) + 1
        if callee in local_names:
            fs.calls.append(("<module>", callee, line))
        # Also record external calls
        elif re.match(r"^[\w$]+$", callee):
            fs.calls.append(("<module>", callee, line))
