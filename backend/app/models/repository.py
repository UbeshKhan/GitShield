"""Repository domain models."""

from __future__ import annotations

from pydantic import BaseModel, Field

from .finding import SourceFileContent


class RepoMeta(BaseModel):
    """Metadata describing a GitHub repository."""

    owner: str
    name: str
    full_name: str
    default_branch: str = "main"
    branch: str = "main"
    description: str = ""
    language: str | None = None
    license: str | None = None
    stars: int = 0
    forks: int = 0
    open_issues: int = 0
    private: bool = False
    created_at: str | None = None
    updated_at: str | None = None
    size_kb: int | None = None
    topics: list[str] = Field(default_factory=list)

    def full_repo(self) -> str:
        return self.full_name


class BranchInfo(BaseModel):
    """A single Git branch."""

    name: str
    commit_sha: str | None = None
    protected: bool = False


class RepoSourceFile(BaseModel):
    """A fetched source file, ready for the analyzers."""

    path: str
    content: str
    size_bytes: int
    language: str | None = None
    commit_sha: str | None = None

    def as_source_file(self) -> SourceFileContent:
        return SourceFileContent(
            path=self.path,
            content=self.content,
            size_bytes=self.size_bytes,
            language=self.language,
            commit_sha=self.commit_sha,
        )
