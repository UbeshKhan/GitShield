"""Python source symbol extractor using the stdlib ``ast`` module.

Extracts functions, classes, imports, module-level variables, and
function call references from Python source. Falls back gracefully on
syntax errors (returns an empty ``FileSymbols`` for that file).
"""

from __future__ import annotations

import ast
import logging

from .models import (
    ClassSymbol,
    FileSymbols,
    FunctionSymbol,
    ImportSymbol,
    VariableSymbol,
)

logger = logging.getLogger(__name__)


def parse_python_symbols(path: str, source: str) -> FileSymbols:
    """Parse a Python source file and return its symbols.

    Args:
        path: repository-relative file path (for identification only).
        source: the full source text.

    Returns:
        A :class:`FileSymbols` populated with functions, classes,
        imports, variables, and call references. An empty record is
        returned when the source cannot be parsed (syntax error).
    """
    fs = FileSymbols(path=path, language="python")
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        logger.debug("Python parse error in %s", path)
        return fs

    if isinstance(tree, ast.Module):
        _extract_imports(tree, fs)
        _extract_top_level(tree, fs)
        _extract_calls(tree, fs, source)
    return fs


# ------------------------------------------------------------------ #
# Internal helpers
# ------------------------------------------------------------------ #
def _extract_imports(tree: ast.AST, fs: FileSymbols) -> None:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                fs.imports.append(
                    ImportSymbol(
                        module=alias.name,
                        names=(),
                        alias=alias.asname,
                        line=node.lineno,
                    )
                )
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            is_rel = bool(node.level)
            for alias in node.names:
                fs.imports.append(
                    ImportSymbol(
                        module=module,
                        names=(alias.name,),
                        alias=alias.asname,
                        line=node.lineno,
                        is_relative=is_rel,
                        level=node.level,
                    )
                )


def _extract_top_level(tree: ast.Module, fs: FileSymbols) -> None:
    """Walk the module body, extracting classes, functions, and vars."""
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            fs.classes.append(_class_symbol(node))
            # Nested functions (methods)
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef | ast.AsyncFunctionDef):
                    fs.functions.append(_function_symbol(sub, parent_class=node.name))
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            fs.functions.append(_function_symbol(node))
        elif isinstance(node, ast.Assign):
            # Module-level variable assignment (single target only)
            if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                fs.variables.append(
                    VariableSymbol(
                        name=node.targets[0].id,
                        line=node.lineno,
                        inferred_type=_infer_type(node.value),
                    )
                )


def _class_symbol(node: ast.ClassDef) -> ClassSymbol:
    bases = []
    for b in node.bases:
        if isinstance(b, ast.Name):
            bases.append(b.id)
        elif isinstance(b, ast.Attribute):
            bases.append(ast.unparse(b))
    methods = [n.name for n in node.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
    decorators = [ast.unparse(d) for d in node.decorator_list]
    doc = ast.get_docstring(node) or ""
    return ClassSymbol(
        name=node.name,
        start_line=node.lineno,
        end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
        bases=tuple(bases),
        methods=tuple(methods),
        docstring=doc[:200],
        decorators=tuple(decorators),
    )


def _function_symbol(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    parent_class: str = "",
) -> FunctionSymbol:
    params = []
    for a in node.args.args:
        params.append(a.arg)
    for a in node.args.posonlyargs:
        params.append(a.arg)
    if node.args.vararg:
        params.append("*" + node.args.vararg.arg)
    if node.args.kwarg:
        params.append("**" + node.args.kwarg.arg)

    decorators = [ast.unparse(d) for d in node.decorator_list]
    doc = ast.get_docstring(node) or ""
    is_method = bool(parent_class) and node.args.args  # has self/cls
    # Don't include 'self' in params for methods
    if is_method and params and params[0] in ("self", "cls"):
        params = params[1:]

    return FunctionSymbol(
        name=node.name,
        start_line=node.lineno,
        end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
        params=tuple(params),
        decorators=tuple(decorators),
        is_async=isinstance(node, ast.AsyncFunctionDef),
        docstring=doc[:200],
        parent_class=parent_class,
    )


def _infer_type(value: ast.AST) -> str:
    """Very rough type inference for simple literals."""
    if isinstance(value, ast.Constant):
        return type(value.value).__name__
    if isinstance(value, ast.List | ast.Tuple | ast.Set | ast.Dict):
        return type(value).__name__
    if isinstance(value, ast.Call):
        if isinstance(value.func, ast.Name):
            return value.func.id
    return ""


def _extract_calls(tree: ast.AST, fs: FileSymbols, source: str) -> None:
    """Find function call references: (caller, callee, line)."""
    # Build a set of known function names in this file for quick lookup.
    local_funcs = {f.name for f in fs.functions}
    local_classes = {c.name for c in fs.classes}

    # Track which function (by name) each call site belongs to.
    # We do this by walking the AST and maintaining a "current function" stack.
    _call_visitor(fs, tree, local_funcs | local_classes, source)


def _call_visitor(
    fs: FileSymbols,
    tree: ast.AST,
    local_names: set[str],
    source: str,
) -> None:
    """Walk the AST tracking the enclosing function and recording calls."""

    def visit(node: ast.AST, current_func: str = "") -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            current_func = node.name
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Call):
                callee = ""
                if isinstance(child.func, ast.Name):
                    callee = child.func.id
                elif isinstance(child.func, ast.Attribute):
                    # Strip the object prefix: self.get_user -> get_user
                    # obj.method -> method
                    callee = child.func.attr
                if callee:
                    fs.calls.append((current_func or "<module>", callee, child.lineno))
            visit(child, current_func)

    visit(tree)
