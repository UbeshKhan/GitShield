"""Code intelligence and retrieval layer.

Provides symbol extraction, cross-file relationship tracking, and
focused context retrieval for AI agent prompts.

Usage::

    from app.code_intelligence import build_code_index, retrieve_context

    index = build_code_index(files)
    ctx = retrieve_context(index, files, "src/app.py", target_line=42)
    prompt_block = ctx.to_prompt_block()

All parsers are offline and require no external dependencies:
- Python: stdlib ``ast`` module
- JavaScript / TypeScript: regex-based extraction
"""

from .indexer import build_code_index
from .js_parser import parse_js_symbols
from .models import (
    ClassSymbol,
    CodeContext,
    CodeIndex,
    FileSymbols,
    FunctionSymbol,
    ImportSymbol,
    VariableSymbol,
)
from .python_parser import parse_python_symbols
from .retrieval import build_prompt_context, retrieve_context

__all__ = [
    "build_code_index",
    "build_prompt_context",
    "ClassSymbol",
    "CodeContext",
    "CodeIndex",
    "FileSymbols",
    "FunctionSymbol",
    "ImportSymbol",
    "parse_js_symbols",
    "parse_python_symbols",
    "retrieve_context",
    "VariableSymbol",
]
