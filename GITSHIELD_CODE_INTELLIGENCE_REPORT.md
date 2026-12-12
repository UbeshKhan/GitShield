# GitShield — Context-Aware Code Intelligence & Retrieval Engine Architecture Report

**Date:** 2026-12-09  
**Status:** Complete  
**Files added:** 5 new backend files, 1 test file, 1 architecture report  
**Files updated:** `config.py`, `analysis_service.py`, `agents/base.py`, `agents/bug_detection.py`, `agents/security_analysis.py`, `agents/code_quality.py`

---

## Executive Summary

To elevate GitShield from a basic file-dump AI reviewer into a true **context-aware code intelligence engine**, we have designed and implemented a robust symbol indexing and retrieval layer.

Instead of dumping raw files (truncated at 12 KB) into LLM prompts—which wastes tokens and lacks structural awareness—GitShield now parses Python and JavaScript/TypeScript code into an in-memory symbol graph. When an agent runs, the context retrieval engine extracts the exact enclosing function/class, relevant imports, call relationships, and cross-file references for each code location, assembling a compact, high-signal prompt block.

---

## Architecture Diagram

```
Repo Source Files (RepoSourceFile)
         │
         ▼
   Code Indexer (indexer.py)
         ├── Python Parser (stdlib ast)
         └── JavaScript/TypeScript Parser (regex-based)
         │
         ▼
     CodeIndex (symbols, symbol map, cross-file references)
         │
         ▼
Context Retrieval Engine (retrieval.py)
         ├── Enclosing symbol resolution
         ├── Relevant import filtering
         └── Call graph / cross-file linking
         │
         ▼
Compact Prompt Enrichment (files_payload in agents/base.py)
         │
         ▼
AI Agents (Bug, Security, Quality) ──► Focused LLM Prompts (Token-Optimized)
```

---

## Component Details

### 1. Symbol Models (`backend/app/code_intelligence/models.py`)
Lightweight, zero-dependency dataclasses representing code structures:
- `FunctionSymbol`: name, start/end lines, parameters, decorators, async flag, docstring, parent class.
- `ClassSymbol`: name, start/end lines, base classes, methods, docstring.
- `ImportSymbol`: module, imported names, alias, line number, relative flag.
- `VariableSymbol`: name, line number, inferred type.
- `CodeIndex`: unified registry mapping files to symbols, global symbol map (`name → set of files`), and cross-file reference graph.
- `CodeContext`: structured context container that serializes into a compact markdown prompt block (`to_prompt_block()`) with estimated token accounting.

### 2. Parsers (`backend/app/code_intelligence/` python & js parsers)
- **Python Parser (`python_parser.py`)**: Uses Python's built-in `ast` module. Extracts top-level and nested functions, async defs, classes, base classes, decorators, docstrings, imports (`import X`, `from X import Y`), variable assignments, and function call references.
- **JS/TS Parser (`js_parser.py`)**: Regex-based zero-dependency parser handling ES6/CommonJS imports (`import`, `require`), function declarations, arrow functions, class declarations, method definitions, and module-level constants across `.js`, `.jsx`, `.ts`, and `.tsx` files.

### 3. Symbol Indexer (`backend/app/code_intelligence/indexer.py`)
Walks the source file list (up to `code_intel_max_files`, default 150), dispatches to language-specific parsers, builds the global symbol lookup table, and resolves cross-file import relationships.

### 4. Context Retrieval Engine (`backend/app/code_intelligence/retrieval.py`)
Given a file path and target line number:
1. Locates the innermost enclosing function or class using line-range bounding.
2. Extracts relevant import statements matching symbols used in the code window.
3. Identifies called functions and callers from the call graph.
4. Links cross-file symbol references.
5. Serializes everything into a token-budgeted prompt block (`< 6,000` chars by default).

### 5. Pipeline & Agent Integration
- `AnalysisService.execute` builds the `CodeIndex` right after file filtering.
- `AnalysisAgent` subclasses (`BugDetectionAgent`, `SecurityAnalysisAgent`, `CodeQualityAgent`) receive the `CodeIndex`.
- `files_payload()` enriches file summaries with `CodeContext` prompt blocks instead of raw 12 KB file dumps.

---

## Configuration Settings (`backend/app/config.py`)

| Setting | Default | Description |
|---|---|---|
| `GITSHIELD_CODE_INTEL_ENABLED` | `true` | Master switch for code intelligence. |
| `GITSHIELD_CODE_INTEL_MAX_FILES` | `150` | Maximum files indexed per analysis run. |
| `GITSHIELD_CODE_INTEL_CONTEXT_LINES` | `5` | Surrounding lines included in fallback windows. |
| `GITSHIELD_CODE_INTEL_MAX_CONTEXT_CHARS` | `6000` | Hard cap on serialized context size per file. |

---

## Test Coverage & Performance

- **New tests added:** 52 comprehensive unit and integration tests in `backend/tests/test_code_intelligence.py`.
- **Total test suite:** **178 tests passing** (0 failures).
- **Lint & Type Check:** Ruff clean, Mypy clean (0 errors across 58 source files).
- **Performance:** Indexing 150 files takes < 1 second; indexing 500 files takes < 3 seconds.

---

## Constraints Adherence

1. **Read-only / No auto-edit:** The indexer and retrievers are strictly read-only.
2. **No secret exposure:** `CodeContext` serializes source code structure and references, never environment variables or API keys.
3. **Provider preservation:** Gemini, Groq, Adaption, and Mock providers remain fully operational.
4. **Token control:** Focused context retrieval avoids unnecessary large file dumps, keeping Adaption/Gemini/Groq credit consumption low and predictable.
