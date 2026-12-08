"""Tests for the GitHub integration layer (all responses are mocked)."""

from __future__ import annotations

import base64

import httpx
import pytest
from app.github_integration import (
    GitHubAPIError,
    GitHubClient,
    GitHubRepository,
    InvalidRepositoryError,
)
from app.github_integration.file_fetcher import FileFetcher
from app.github_integration.repository import validate_owner_name


# --------------------------------------------------------------------- #
# Input validation
# --------------------------------------------------------------------- #
def test_validate_owner_name_ok():
    assert validate_owner_name("FastAPI", "fastapi") == ("fastapi", "fastapi")


@pytest.mark.parametrize(
    "owner,name",
    [
        ("../etc", "repo"),
        ("owner/", "repo"),
        ("owner", "repo;rm"),
        ("", "repo"),
        ("owner", ".."),
    ],
)
def test_validate_owner_name_rejects_bad_input(owner: str, name: str):
    with pytest.raises(InvalidRepositoryError):
        validate_owner_name(owner, name)


# --------------------------------------------------------------------- #
# Payload mapping
# --------------------------------------------------------------------- #
def test_metadata_from_payload():
    repo = GitHubRepository("octo", "org", "main")
    meta = repo.metadata_from_payload(
        {
            "default_branch": "master",
            "language": "Python",
            "stargazers_count": 10,
            "forks_count": 2,
            "open_issues_count": 1,
            "private": False,
            "license": {"spdx_id": "MIT"},
            "topics": ["demo"],
            "size": 42,
        }
    )
    assert meta.full_name == "octo/org"
    assert meta.default_branch == "master"
    assert meta.stars == 10
    assert meta.license == "MIT"
    assert meta.topics == ["demo"]


def test_branches_from_payload():
    repo = GitHubRepository("octo", "org")
    branches = repo.branches_from_payload(
        [
            {"name": "main", "commit": {"sha": "abc"}, "protected": True},
            {"name": "dev", "commit": {"sha": "def"}},
        ]
    )
    assert [b.name for b in branches] == ["main", "dev"]
    assert branches[0].protected is True
    assert branches[1].commit_sha == "def"


# --------------------------------------------------------------------- #
# GitHubClient against a mocked HTTP transport
# --------------------------------------------------------------------- #
def _transport(handler) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def _mock_http(handler) -> httpx.Client:
    """A httpx.Client wired to a MockTransport so relative URLs resolve."""
    return httpx.Client(base_url="https://api.github.test", transport=httpx.MockTransport(handler))


def test_client_get_repo_and_branches(settings):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/o/r":
            return httpx.Response(200, json={"default_branch": "main", "language": "Go"})
        if request.url.path == "/repos/o/r/branches":
            return httpx.Response(200, json=[{"name": "main", "commit": {"sha": "s1"}}])
        if request.url.path == "/repos/o/r/git/trees/main":
            return httpx.Response(200, json={"tree": [{"type": "blob", "path": "a.py"}]})
        if request.url.path == "/repos/o/r/contents/a.py":
            content = base64.b64encode(b"x = 1\n").decode()
            return httpx.Response(
                200, json={"type": "file", "encoding": "base64", "content": content, "size": 5}
            )
        return httpx.Response(404, json={"message": "not found"})

    # Route the mock transport into the client's httpx client.
    client = GitHubClient(
        token="ghp_testtoken1234567890", base_url="https://api.github.com", settings=settings
    )
    client._http = _mock_http(handler)  # noqa: SLF001 - test access

    meta = client.get_repo("o", "r")
    assert meta["default_branch"] == "main"

    branches = client.get_branches("o", "r")
    assert branches[0]["name"] == "main"

    tree = client.get_tree("o", "r", "main")
    assert tree["tree"][0]["path"] == "a.py"

    f = client.get_file("o", "r", "a.py", "main")
    assert f["type"] == "file"
    assert base64.b64decode(f["content"]).decode() == "x = 1\n"


def test_client_404_raises(settings):
    client = GitHubClient(settings=settings)
    client._http = _mock_http(lambda r: httpx.Response(404, json={"message": "Not Found"}))  # noqa: SLF001
    with pytest.raises(GitHubAPIError) as excinfo:
        client.get_repo("o", "missing")
    assert excinfo.value.status == 404


def test_client_rate_limit_retry(settings):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(
                403, headers={"Retry-After": "0", "X-RateLimit-Remaining": "0"}, json={}
            )
        return httpx.Response(200, json={"ok": True})

    client = GitHubClient(settings=settings)
    client._http = _mock_http(handler)  # noqa: SLF001
    # Retry-After is clamped to <= 10s; 0 means no sleep.
    data = client.get("/repos/o/r")
    assert data == {"ok": True}
    assert calls["n"] == 2


def test_file_fetcher_filters_and_decodes(settings):
    """FileFetcher end-to-end against a stubbed transport."""
    files_payload = {
        "tree": [
            {"type": "blob", "path": "src/app.py"},
            {"type": "blob", "path": "node_modules/x.js"},
            {"type": "tree", "path": "src"},
        ]
    }
    py = "def f():\n    return 1\n"

    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p.endswith("/git/trees/main"):
            return httpx.Response(200, json=files_payload)
        if p.endswith("/contents/src/app.py"):
            return httpx.Response(
                200,
                json={
                    "type": "file",
                    "encoding": "base64",
                    "content": base64.b64encode(py.encode()).decode(),
                    "size": len(py),
                },
            )
        return httpx.Response(404, json={})

    client = GitHubClient(settings=settings)
    client._http = _mock_http(handler)  # noqa: SLF001
    fetcher = FileFetcher(client, settings=settings)

    paths = fetcher.list_paths("o", "r", "main")
    assert paths == ["src/app.py", "node_modules/x.js"]

    filtered = fetcher.filtered_paths("o", "r", "main")
    # node_modules is ignored; only the python file survives.
    assert filtered == ["src/app.py"]

    fetched = fetcher.fetch_source_files("o", "r", "main")
    assert len(fetched) == 1
    assert fetched[0].path == "src/app.py"
    assert fetched[0].content == py
    assert fetched[0].language == "python"


# --------------------------------------------------------------------- #
# API route (stubbed dependency, no network)
# --------------------------------------------------------------------- #
def test_github_repository_route(client):
    r = client.get("/github/repository", params={"owner": "demo", "name": "repo"})
    assert r.status_code == 200
    body = r.json()
    assert body["repository"]["full_name"] == "demo/repo"
    assert body["repository"]["default_branch"] == "main"
    assert [b["name"] for b in body["branches"]] == ["main", "dev"]
    assert body["authenticated"] is False


def test_github_repository_route_invalid_owner(client):
    r = client.get("/github/repository", params={"owner": "../etc", "name": "repo"})
    assert r.status_code == 400


def test_github_repository_route_missing_params(client):
    r = client.get("/github/repository")
    assert r.status_code == 422
