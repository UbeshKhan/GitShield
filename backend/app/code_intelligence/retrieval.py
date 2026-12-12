"""Context retrieval engine.

Given a file path, optional line number, and a code index, retrieves the
relevant surrounding code, imports, call relationships, and cross-file
references. The result is a :class:`CodeContext` that can be serialized
into a compact prompt block for AI agents.

This replaces the blunt 12 KB truncation in :func:`files_payload` with
targeted, symbol-aware context.
"""

from __future__ import annotations

import logging

from ..models import SourceFileContent
from .models import CodeContext, CodeIndex, FileSymbols

logger = logging.getLogger(__name__)

#: Default number of lines of context before/after a target line.
DEFAULT_CONTEXT_LINES = 5


def retrieve_context(
    index: CodeIndex,
    files: list[SourceFileContent],
    file_path: str,
    target_line: int | None = None,
    *,
    context_lines: int = DEFAULT_CONTEXT_LINES,
    max_context_chars: int = 6000,
) -> CodeContext:
    """Retrieve focused context for a specific file and optional line.

    Args:
        index: the populated code index.
        files: the source files (for content lookup).
        file_path: repository-relative path.
        target_line: 1-based line number, or None for whole-file context.
        context_lines: how many lines of surrounding context to include.
        max_context_chars: hard cap on the serialized context block.

    Returns:
        A :class:`CodeContext` with the relevant code, imports, and
        call/cross-file relationships.
    """
    ctx = CodeContext(file_path=file_path, target_line=target_line)
    fs: FileSymbols | None = index.files.get(file_path)
    file_content = _find_content(files, file_path)
    lines = file_content.splitlines() if file_content else []

    if fs is None or not lines:
        # No index data — fall back to a raw line window
        if target_line and lines:
            start = max(0, target_line - 1 - context_lines)
            end = min(len(lines), target_line - 1 + context_lines + 1)
            ctx.relevant_lines = _with_line_numbers(lines[start:end], start + 1)
        return ctx

    # Find the enclosing symbol
    if target_line:
        enc, enc_start, enc_end = _enclosing_symbol(fs, target_line)
        ctx.enclosing_symbol = enc
        ctx.enclosing_start = enc_start
        ctx.enclosing_end = enc_end

        # Relevant code: the enclosing symbol's body, or a line window
        if enc_start and enc_end:
            body_start = max(enc_start - 1, 0)
            body_end = min(enc_end, len(lines))
            ctx.relevant_lines = _with_line_numbers(lines[body_start:body_end], body_start + 1)
        else:
            start = max(0, target_line - 1 - context_lines)
            end = min(len(lines), target_line - 1 + context_lines + 1)
            ctx.relevant_lines = _with_line_numbers(lines[start:end], start + 1)
    else:
        # Whole-file context: just the imports and a few top-level symbols
        if fs.functions:
            top = fs.functions[0]
            ctx.enclosing_symbol = top.name
            ctx.enclosing_start = top.start_line
            ctx.enclosing_end = top.end_line
            body_start = max(top.start_line - 1, 0)
            body_end = min(top.end_line, len(lines))
            ctx.relevant_lines = _with_line_numbers(lines[body_start:body_end], body_start + 1)

    # Relevant imports: keep imports that reference symbols used in the context
    ctx.relevant_imports = _relevant_imports(fs, lines, target_line, context_lines)

    # Called functions (from the call graph)
    if target_line:
        ctx.called_functions = _find_called_functions(fs, target_line, context_lines)
        ctx.caller_functions = _find_callers(fs, index, target_line)

    # Cross-file references
    ctx.cross_file_symbols = _find_cross_file_symbols(index, file_path)

    return ctx


def build_prompt_context(
    index: CodeIndex,
    files: list[SourceFileContent],
    file_path: str,
    target_line: int | None = None,
    *,
    max_chars: int = 6000,
) -> str:
    """Convenience: retrieve context and serialize it for a prompt."""
    ctx = retrieve_context(index, files, file_path, target_line)
    return ctx.to_prompt_block(max_chars=max_chars)


# ------------------------------------------------------------------ #
# Internal helpers
# ------------------------------------------------------------------ #
def _find_content(files: list[SourceFileContent], path: str) -> str:
    for f in files:
        if f.path == path:
            return f.content
    return ""


def _with_line_numbers(lines: list[str], start: int) -> list[str]:
    return [f"{i:4d}  {line}" for i, line in enumerate(lines, start=start)]


def _enclosing_symbol(
    fs: FileSymbols, target_line: int
) -> tuple[str | None, int | None, int | None]:
    """Find the innermost function/class that contains ``target_line``."""
    best: tuple[str | None, int | None, int | None] = (None, None, None)
    best_width = float("inf")

    for f in fs.functions:
        if f.start_line <= target_line <= f.end_line:
            width = f.end_line - f.start_line
            if width < best_width:
                name = f"{f.parent_class}.{f.name}" if f.parent_class else f.name
                best = (name, f.start_line, f.end_line)
                best_width = width

    for c in fs.classes:
        if c.start_line <= target_line <= c.end_line:
            width = c.end_line - c.start_line
            if width < best_width:
                best = (c.name, c.start_line, c.end_line)
                best_width = width

    return best


def _relevant_imports(
    fs: FileSymbols,
    lines: list[str],
    target_line: int | None,
    context_lines: int,
) -> list[str]:
    """Return import lines that are likely relevant to the target code."""
    if not target_line:
        return [f"import {i.module}" for i in fs.imports[:10]]

    # Gather the set of names used in the context window
    start = max(0, target_line - 1 - context_lines)
    end = min(len(lines), target_line - 1 + context_lines + 1)
    window = "\n".join(lines[start:end])

    relevant: list[str] = []
    for imp in fs.imports:
        # Check if any imported name appears in the window
        names_to_check = list(imp.names)
        if not names_to_check and imp.module:
            names_to_check = [imp.module.split(".")[-1]]
        if imp.alias:
            names_to_check.append(imp.alias)

        for name in names_to_check:
            if name and name in window:
                # Format the import line
                if imp.names and len(imp.names) == 1:
                    prefix = "from " if imp.is_relative else "from "
                    module_str = ("." * imp.level) + imp.module if imp.is_relative else imp.module
                    alias_str = f" as {imp.alias}" if imp.alias else ""
                    relevant.append(f"{prefix}{module_str} import {imp.names[0]}{alias_str}")
                else:
                    prefix = "import "
                    module_str = imp.module
                    alias_str = f" as {imp.alias}" if imp.alias else ""
                    relevant.append(f"{prefix}{module_str}{alias_str}")
                break

    return relevant[:10]


def _find_called_functions(fs: FileSymbols, target_line: int, context_lines: int) -> list[str]:
    """Find functions called from the target location."""
    start = target_line - context_lines
    end = target_line + context_lines
    called: list[str] = []
    for _caller, callee, line in fs.calls:
        if start <= line <= end and callee not in called:
            called.append(callee)
    return called[:20]


def _find_callers(fs: FileSymbols, index: CodeIndex, target_line: int) -> list[str]:
    """Find functions that call into the target location (callers)."""
    target_func = _enclosing_symbol(fs, target_line)
    if not target_func[0]:
        return []
    target_name = target_func[0]
    # Also try the bare method name (without class prefix)
    bare_name = target_name.split(".")[-1] if "." in target_name else target_name
    callers: list[str] = []
    for caller, callee, _line in fs.calls:
        if (callee == target_name or callee == bare_name) and caller not in callers:
            callers.append(caller)
    return callers[:10]


def _find_cross_file_symbols(index: CodeIndex, file_path: str) -> list[str]:
    """Find symbols in other files that this file references."""
    results: list[str] = []
    for (importer, _module), targets in index.cross_file_refs.items():
        if importer != file_path:
            continue
        for other_path, symbol in targets:
            ref = f"{symbol} ({other_path})"
            if ref not in results:
                results.append(ref)
    return results[:20]
