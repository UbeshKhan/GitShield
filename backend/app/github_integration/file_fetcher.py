"""Fetch and decode source files from a repository.

Uses the ``git/trees`` endpoint to enumerate paths, then the
``contents`` endpoint to fetch each file. Contents are decoded from
base64. File size and file-count limits come from :class:`Settings`.
"""

from __future__ import annotations

import base64
import logging

from ..config import Settings, get_settings
from ..models import RepoSourceFile, SourceFileContent
from ..utils.file_filter import is_source_file
from .client import GitHubAPIError, GitHubClient

logger = logging.getLogger(__name__)


class FileFetcher:
    """Fetches repository source files through a :class:`GitHubClient`."""

    def __init__(self, client: GitHubClient, settings: Settings | None = None) -> None:
        self.client = client
        self.settings = settings or get_settings()

    # -- tree ---------------------------------------------------------------- #
    def list_paths(self, owner: str, name: str, ref: str) -> list[str]:
        """Return every blob path in the tree at ``ref`` (recursive)."""
        payload = self.client.get_tree(owner, name, ref, recursive=True)
        paths: list[str] = []
        for entry in payload.get("tree", []) or []:
            if entry.get("type") == "blob":
                paths.append(entry.get("path", ""))
        if payload.get("truncated"):
            logger.warning("GitHub tree listing was truncated; continuing with partial data")
        return paths

    def filtered_paths(
        self,
        owner: str,
        name: str,
        ref: str,
        *,
        include_manifests: bool = True,
        limit: int | None = None,
    ) -> list[str]:
        """Return analyzable paths, capped by the configured file limit."""
        max_files = limit or self.settings.github_max_files
        paths = self.list_paths(owner, name, ref)
        kept: list[str] = []
        for p in paths:
            if is_source_file(p):
                kept.append(p)
                if len(kept) >= max_files:
                    break
        if not include_manifests:
            from ..utils.file_filter import DEPENDENCY_MANIFESTS

            kept = [p for p in kept if p.rsplit("/", 1)[-1].lower() not in DEPENDENCY_MANIFESTS]
        return kept

    # -- content ------------------------------------------------------------- #
    def _decode(self, raw: str) -> str:
        return base64.b64decode(raw).decode("utf-8", errors="replace")

    def fetch_file(self, owner: str, name: str, path: str, ref: str) -> RepoSourceFile | None:
        """Fetch a single file; returns None if it is not a source file."""
        if not is_source_file(path):
            return None
        payload = self.client.get_file(owner, name, path, ref)
        if payload.get("type") != "file":
            return None
        encoding = payload.get("encoding", "base64")
        if encoding == "base64":
            content = self._decode(payload.get("content", ""))
        else:
            content = payload.get("content", "")
        size = int(payload.get("size") or 0)
        if size > self.settings.github_max_file_size_kb * 1024:
            logger.debug("Skipping oversized file %s (%d bytes)", path, size)
            return None
        language = _guess_language(path)
        return RepoSourceFile(
            path=path,
            content=content,
            size_bytes=size,
            language=language,
        )

    def fetch_source_files(
        self, owner: str, name: str, ref: str, *, limit: int | None = None
    ) -> list[RepoSourceFile]:
        """Fetch every analyzable file up to the configured limit."""
        paths = self.filtered_paths(owner, name, ref, limit=limit)
        files: list[RepoSourceFile] = []
        for p in paths:
            try:
                f = self.fetch_file(owner, name, p, ref)
            except GitHubAPIError as exc:
                logger.warning("Could not fetch %s: %s", p, exc)
                continue
            if f is not None:
                files.append(f)
        return files

    def to_source_files(self, files: list[RepoSourceFile]) -> list[SourceFileContent]:
        return [f.as_source_file() for f in files]


def _guess_language(path: str) -> str | None:
    """Very small extension->language map (no external deps)."""
    ext = path.rsplit(".", 1)[-1].lower() if "." in path else ""
    return {
        "py": "python",
        "pyi": "python",
        "js": "javascript",
        "jsx": "javascript",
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
        "h": "c",
        "cpp": "cpp",
        "hpp": "cpp",
        "cc": "cpp",
        "cs": "csharp",
        "sh": "shell",
        "ps1": "powershell",
        "lua": "lua",
        "vue": "vue",
        "svelte": "svelte",
        "toml": "toml",
        "json": "json",
        "yaml": "yaml",
        "yml": "yaml",
        "txt": "text",
    }.get(ext)
