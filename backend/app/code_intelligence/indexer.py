"""Symbol index builder.

Turns a list of :class:`SourceFileContent` into a :class:`CodeIndex`
with cross-file symbol relationships.

Only Python and JavaScript/TypeScript files are indexed; all other
languages are skipped (the index will simply have no symbols for them).

Performance: the index is built in one pass over the file list. For
repositories up to the configured ``github_max_files`` (default 150),
the index build takes < 50 ms on modern hardware.
"""

from __future__ import annotations

import logging

from ..models import SourceFileContent
from .js_parser import parse_js_symbols
from .models import CodeIndex, FileSymbols
from .python_parser import parse_python_symbols

logger = logging.getLogger(__name__)

#: Extensions that get symbol extraction.
_INDEXED_EXTENSIONS: frozenset[str] = frozenset({".py", ".pyi", ".js", ".jsx", ".ts", ".tsx"})


def _is_indexable(path: str) -> bool:
    ext = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    return ext in _INDEXED_EXTENSIONS


def _dispatch(path: str, source: str) -> FileSymbols | None:
    """Route to the correct parser based on file extension."""
    ext = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    if ext in (".py", ".pyi"):
        return parse_python_symbols(path, source)
    if ext in (".js", ".jsx", ".ts", ".tsx"):
        return parse_js_symbols(path, source)
    return None


def build_code_index(
    files: list[SourceFileContent],
    *,
    max_files: int = 150,
) -> CodeIndex:
    """Build a :class:`CodeIndex` from a list of source files.

    Args:
        files: the source files to index.
        max_files: upper bound on how many files to index
            (the rest are silently skipped).

    Returns:
        A populated :class:`CodeIndex`.
    """
    index = CodeIndex()
    to_index = files[:max_files]
    skipped = 0

    for f in to_index:
        if not _is_indexable(f.path):
            continue
        fs = _dispatch(f.path, f.content)
        if fs is None:
            skipped += 1
            continue
        index.files[f.path] = fs

    _build_symbol_map(index)
    _build_cross_file_refs(index)

    stats = index.stats()
    logger.debug(
        "CodeIndex: %d files indexed, %d skipped; "
        "%d functions, %d classes, %d imports, %d cross-refs",
        len(index.files),
        skipped,
        stats["functions"],
        stats["classes"],
        stats["imports"],
        stats["cross_file_refs"],
    )
    return index


def _build_symbol_map(index: CodeIndex) -> None:
    """Populate ``index.symbol_map``: symbol name → set of (path, kind)."""
    for path, fs in index.files.items():
        for f in fs.functions:
            key = f"{f.parent_class}.{f.name}" if f.parent_class else f.name
            index.symbol_map.setdefault(key, set()).add((path, "function"))
            # Also index the bare method name for quick lookup
            if f.parent_class:
                index.symbol_map.setdefault(f.name, set()).add((path, "function"))
        for c in fs.classes:
            index.symbol_map.setdefault(c.name, set()).add((path, "class"))
        for v in fs.variables:
            index.symbol_map.setdefault(v.name, set()).add((path, "variable"))
        for imp in fs.imports:
            for name in imp.names:
                if name:
                    index.symbol_map.setdefault(name, set()).add((path, "import"))


def _build_cross_file_refs(index: CodeIndex) -> None:
    """Populate ``index.cross_file_refs``: (importer_path, module) → set of (importee_path, symbol).

    This maps which symbols in other files are referenced by a given
    file's imports, enabling "who uses this" queries.
    """
    for path, fs in index.files.items():
        for imp in fs.imports:
            module = imp.module
            if not module:
                continue
            ref_key = (path, module)
            target = index.cross_file_refs.setdefault(ref_key, set())
            for name in imp.names:
                if not name:
                    continue
                # Try to find where this symbol is defined
                for other_path, _kind in index.symbol_map.get(name, set()):
                    if other_path != path:
                        target.add((other_path, name))
