"""Code intelligence data models.

Defines the core data structures for the symbol index and context retrieval
layer. All models are lightweight dataclasses — no Pydantic, no external
dependencies.

Architecture:
    SourceFileContent ──► SymbolIndexer ──► CodeIndex
                                              │
                                              ▼
                                        ContextRetriever
                                              │
                                              ▼
                                      CodeContext (prompt enrichment)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# ------------------------------------------------------------------ #
# Symbol types
# ------------------------------------------------------------------ #
@dataclass(frozen=True)
class ImportSymbol:
    """An import statement: ``import os`` / ``from os import path``."""

    module: str
    names: tuple[str, ...]  # empty for plain ``import X``
    alias: str | None = None
    line: int = 0
    is_relative: bool = False  # True for ``from . import X``
    level: int = 0


@dataclass(frozen=True)
class FunctionSymbol:
    """A function or method definition."""

    name: str
    start_line: int
    end_line: int
    params: tuple[str, ...] = ()
    decorators: tuple[str, ...] = ()
    is_async: bool = False
    docstring: str = ""
    # For methods: the enclosing class name; empty for module-level functions.
    parent_class: str = ""


@dataclass(frozen=True)
class ClassSymbol:
    """A class definition."""

    name: str
    start_line: int
    end_line: int
    bases: tuple[str, ...] = ()
    methods: tuple[str, ...] = ()  # method names defined directly in this class
    docstring: str = ""
    decorators: tuple[str, ...] = ()


@dataclass(frozen=True)
class VariableSymbol:
    """A module-level or class-level variable assignment."""

    name: str
    line: int
    parent_class: str = ""
    inferred_type: str = ""


# ------------------------------------------------------------------ #
# Per-file symbol record
# ------------------------------------------------------------------ #
@dataclass
class FileSymbols:
    """All symbols extracted from a single source file."""

    path: str
    language: str = ""
    functions: list[FunctionSymbol] = field(default_factory=list)
    classes: list[ClassSymbol] = field(default_factory=list)
    imports: list[ImportSymbol] = field(default_factory=list)
    variables: list[VariableSymbol] = field(default_factory=list)
    # Call references: (caller_func_name, called_func_name, line)
    calls: list[tuple[str, str, int]] = field(default_factory=list)

    def all_symbols(self) -> list[dict[str, Any]]:
        """Flat list of every symbol for quick lookup."""
        out: list[dict[str, Any]] = []
        for f in self.functions:
            out.append(
                {"kind": "function", "name": f.name, "start": f.start_line, "end": f.end_line}
            )
        for c in self.classes:
            out.append({"kind": "class", "name": c.name, "start": c.start_line, "end": c.end_line})
        for i in self.imports:
            out.append({"kind": "import", "name": i.module, "line": i.line})
        return out


# ------------------------------------------------------------------ #
# The full code index
# ------------------------------------------------------------------ #
@dataclass
class CodeIndex:
    """Symbol index across all analysed files in a run."""

    files: dict[str, FileSymbols] = field(default_factory=dict)
    # Reverse mapping: symbol name → set of (file_path, symbol_kind)
    symbol_map: dict[str, set[tuple[str, str]]] = field(default_factory=dict)
    # Cross-file references: (importer_file, module) → set of (importee_file, symbol_name)
    cross_file_refs: dict[tuple[str, str], set[tuple[str, str]]] = field(default_factory=dict)

    def stats(self) -> dict[str, int]:
        return {
            "files_indexed": len(self.files),
            "functions": sum(len(fs.functions) for fs in self.files.values()),
            "classes": sum(len(fs.classes) for fs in self.files.values()),
            "imports": sum(len(fs.imports) for fs in self.files.values()),
            "cross_file_refs": sum(len(v) for v in self.cross_file_refs.values()),
        }


# ------------------------------------------------------------------ #
# Retrieved context (what gets injected into prompts)
# ------------------------------------------------------------------ #
@dataclass
class CodeContext:
    """Focused context for a specific finding location.

    This is what gets serialized into the AI prompt instead of the raw
    12 KB file dump.
    """

    file_path: str
    target_line: int | None = None
    # The enclosing symbol (function/class) that contains the target line.
    enclosing_symbol: str | None = None
    enclosing_start: int | None = None
    enclosing_end: int | None = None
    # The relevant source lines (the enclosing symbol's body, capped).
    relevant_lines: list[str] = field(default_factory=list)
    # Import statements from the file that are relevant to the context.
    relevant_imports: list[str] = field(default_factory=list)
    # Functions this code calls (from the index).
    called_functions: list[str] = field(default_factory=list)
    # Functions that call into this code (callers).
    caller_functions: list[str] = field(default_factory=list)
    # Cross-file references: symbols in other files that this file imports.
    cross_file_symbols: list[str] = field(default_factory=list)
    # Total estimated tokens for this context (rough: chars / 4).
    estimated_tokens: int = 0

    def to_prompt_block(self, *, max_chars: int = 6000) -> str:
        """Serialize this context into a compact prompt block."""
        parts: list[str] = []
        parts.append(f"File: {self.file_path}")
        if self.enclosing_symbol:
            sym = (
                f"Enclosing symbol: {self.enclosing_symbol}"
                f" (lines {self.enclosing_start}–{self.enclosing_end})"
            )
            parts.append(sym)
        if self.relevant_imports:
            parts.append("Relevant imports:")
            for imp in self.relevant_imports[:10]:
                parts.append(f"  {imp}")
        if self.called_functions:
            parts.append(f"Calls: {', '.join(self.called_functions[:15])}")
        if self.caller_functions:
            parts.append(f"Called by: {', '.join(self.caller_functions[:10])}")
        if self.cross_file_symbols:
            xfs = ", ".join(self.cross_file_symbols[:15])
            parts.append(f"Related symbols in other files: {xfs}")
        if self.relevant_lines:
            parts.append("Relevant code:")
            parts.append("```")
            parts.extend(self.relevant_lines[:120])
            parts.append("```")
        block = "\n".join(parts)
        if len(block) > max_chars:
            block = block[:max_chars] + "\n…(truncated)"
        self.estimated_tokens = len(block) // 4
        return block
