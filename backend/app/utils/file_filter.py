"""File filtering utilities.

Decides which repository files are worth feeding to the analysis pipeline,
based on language/extension and size limits. Repository contents are treated
as untrusted data and are never executed.
"""

from __future__ import annotations

from dataclasses import dataclass

# Extensions considered "source code" by the analyzers.
SUPPORTED_SOURCE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".py",
        ".pyi",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".go",
        ".rs",
        ".rb",
        ".php",
        ".java",
        ".kt",
        ".scala",
        ".swift",
        ".c",
        ".h",
        ".cpp",
        ".hpp",
        ".cc",
        ".cs",
        ".sh",
        ".ps1",
        ".lua",
        ".vue",
        ".svelte",
    }
)

# Dependency manifests that the dependency agent can understand.
DEPENDENCY_MANIFESTS: frozenset[str] = frozenset(
    {
        "requirements.txt",
        "requirements-dev.txt",
        "pyproject.toml",
        "setup.py",
        "setup.cfg",
        "package.json",
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "cargo.toml",
        "go.mod",
        "go.sum",
        "pom.xml",
        "build.gradle",
        "Gemfile",
        "composer.json",
    }
)

# Directories that are almost always noise.
IGNORED_DIRECTORIES: frozenset[str] = frozenset(
    {
        "node_modules",
        ".git",
        "dist",
        "build",
        "__pycache__",
        "vendor",
        ".venv",
        "venv",
        "target",
        "coverage",
        ".next",
        "out",
        ".idea",
        ".vscode",
        "migrations",
    }
)


@dataclass(frozen=True)
class SourceFile:
    """A single source file to analyze."""

    path: str
    content: str
    size_bytes: int


def is_source_file(path: str) -> bool:
    """Return True when ``path`` looks like an analyzable source file."""
    if _in_ignored_dir(path):
        return False
    ext = "." + path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""
    base = path.rsplit("/", 1)[-1].lower()
    if base in DEPENDENCY_MANIFESTS:
        return True
    return ext in SUPPORTED_SOURCE_EXTENSIONS


def is_dependency_manifest(path: str) -> bool:
    """Return True when ``path`` is a dependency manifest."""
    base = path.rsplit("/", 1)[-1].lower()
    return base in DEPENDENCY_MANIFESTS


def _in_ignored_dir(path: str) -> bool:
    parts = [p.lower() for p in path.split("/")]
    # The filename itself is the last part; only check the directories.
    return any(part in IGNORED_DIRECTORIES for part in parts[:-1])


def filter_files(
    files: list[SourceFile],
    *,
    max_files: int = 150,
    max_size_bytes: int = 1024 * 1024,
) -> tuple[list[SourceFile], int, int]:
    """Return (kept, dropped_by_size, dropped_by_cap).

    Keeps only analyzable source files under the size limit, capped at
    ``max_files``. This bounds the memory and token cost of a run.
    """
    kept: list[SourceFile] = []
    dropped_by_size = 0
    for f in files:
        if not is_source_file(f.path):
            continue
        if f.size_bytes > max_size_bytes:
            dropped_by_size += 1
            continue
        kept.append(f)
        if len(kept) >= max_files:
            break
    dropped_by_cap = max(0, len(files) - len(kept) - dropped_by_size)
    return kept, dropped_by_size, dropped_by_cap


def dependency_manifests(files: list[SourceFile]) -> list[SourceFile]:
    """Return only the dependency manifests from ``files``."""
    return [f for f in files if is_dependency_manifest(f.path)]
