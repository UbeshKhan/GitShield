"""Shared fixtures for the GitShield test suite.

Every fixture is hermetic: no network, no GitHub credentials, no LLM keys.
"""

from __future__ import annotations

import base64
import os
import tempfile
from typing import Any

import pytest

# Point the cached settings at a session-local temp dir so importing the
# app (create_app -> init_db) never touches a real data/ or reports/.
_TMP = tempfile.mkdtemp(prefix="gitshield-tests-")
os.environ["DATABASE_PATH"] = os.path.join(_TMP, "gitshield.db")
os.environ["REPORTS_DIR"] = os.path.join(_TMP, "reports")
os.environ["AI_PROVIDER"] = "mock"
os.environ["GITHUB_TOKEN"] = ""
# Supabase Auth in tests: asymmetric JWKS is tested separately; the rest of
# the suite signs HS256 tokens with this development-only secret.
os.environ["SUPABASE_JWT_SECRET"] = "test-supabase-jwt-secret"
os.environ["SUPABASE_JWT_AUDIENCE"] = "authenticated"

from app.config import Settings  # noqa: E402
from app.llm import MockProvider  # noqa: E402
from app.models import SourceFileContent  # noqa: E402
from app.services import AnalysisService  # noqa: E402
from app.storage import ReportStore, RunStore  # noqa: E402
from app.storage import database as db_module  # noqa: E402

# --------------------------------------------------------------------- #
# Sample data
# --------------------------------------------------------------------- #
# A small, intentionally-unsafe Python file that exercises every scanner.
_SAMPLE_PY = '''"""A deliberately unsafe module used by tests."""
import os
import pickle
import random
import yaml
import hashlib

API_KEY = "sk-live-abc123def456"
password = "hunter2secret"

def run(cmd):
    return os.system(cmd)

def load(data):
    return pickle.loads(data)

def check(doc):
    return yaml.load(doc)

def digest(s):
    return hashlib.md5(s.encode())

def rand_token():
    return random.choice("abc")

def run_sql(q, cursor):
    return cursor.execute(f"SELECT * FROM users WHERE name='{q}'")

def bad(x=[]):
    x.append(1)
    return x

def buggy(n):
    if n == 0.5:
        return True
    return False

def swallow():
    try:
        do()
    except:
        pass
'''

_SAMPLE_REQ = """requests==2.4.1
urllib3
pyyaml
"""

_SAMPLE_PKG = """{
  "name": "demo",
  "dependencies": { "lodash": "*", "react": "^18.0.0" }
}"""


def sample_files() -> list[SourceFileContent]:
    return [
        SourceFileContent(
            path="app/unsafe.py", content=_SAMPLE_PY, size_bytes=len(_SAMPLE_PY), language="python"
        ),
        SourceFileContent(
            path="requirements.txt",
            content=_SAMPLE_REQ,
            size_bytes=len(_SAMPLE_REQ),
            language="text",
        ),
        SourceFileContent(
            path="package.json", content=_SAMPLE_PKG, size_bytes=len(_SAMPLE_PKG), language="json"
        ),
    ]


def b64(payload: str) -> str:
    return base64.b64encode(payload.encode()).decode()


# --------------------------------------------------------------------- #
# Stub GitHub client (no network)
# --------------------------------------------------------------------- #
class StubGitHubClient:
    """A stand-in for GitHubClient that serves canned payloads."""

    def __init__(
        self,
        repo_payload: dict[str, Any] | None = None,
        branches: list[dict[str, Any]] | None = None,
        files: list[SourceFileContent] | None = None,
    ) -> None:
        self.repo_payload = repo_payload or {
            "full_name": "demo/repo",
            "default_branch": "main",
            "description": "demo",
            "language": "Python",
            "stargazers_count": 3,
            "forks_count": 1,
            "open_issues_count": 2,
            "private": False,
            "created_at": "2020-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z",
            "size": 120,
            "topics": ["demo"],
            "license": {"spdx_id": "MIT"},
        }
        self.branches = branches or [
            {"name": "main", "commit": {"sha": "abc123"}, "protected": True},
            {"name": "dev", "commit": {"sha": "def456"}, "protected": False},
        ]
        self.files = files if files is not None else sample_files()

    def get_repo(self, owner: str, name: str) -> dict[str, Any]:
        return dict(self.repo_payload)

    def get_branches(self, owner: str, name: str, per_page: int = 100) -> list[dict[str, Any]]:
        return list(self.branches)

    def get_tree(self, owner: str, name: str, ref: str, recursive: bool = True) -> dict[str, Any]:
        return {
            "tree": [{"type": "blob", "path": f.path} for f in self.files],
            "truncated": False,
        }

    def get_file(self, owner: str, name: str, path: str, ref: str) -> dict[str, Any]:
        for f in self.files:
            if f.path == path:
                return {
                    "type": "file",
                    "encoding": "base64",
                    "content": b64(f.content),
                    "size": f.size_bytes,
                }
        raise KeyError(f"no such file {path!r} in stub")

    def get_rate_limit(self) -> dict[str, Any]:
        return {"resources": {}, "rate": {"remaining": 42}}

    def authenticated(self) -> bool:
        return False

    def close(self) -> None:
        return None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None


# --------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------- #
@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        app_env="test",
        ai_provider="mock",
        database_path=str(tmp_path / "gitshield.db"),
        reports_dir=str(tmp_path / "reports"),
        github_token=None,
        _env_file=None,  # ignore a stray .env in the working directory
    )


@pytest.fixture
def mock_provider() -> MockProvider:
    return MockProvider()


@pytest.fixture
def sample_files_fixture() -> list[SourceFileContent]:
    return sample_files()


@pytest.fixture
def stub_github() -> StubGitHubClient:
    return StubGitHubClient()


@pytest.fixture
def db(settings):
    """A function-scoped database on the temp path."""
    return db_module.init_db(settings=settings, path=settings.database_path)


@pytest.fixture
def test_user(db) -> dict:
    """A real Supabase-style profile row on the test database."""
    import uuid

    user_id = str(uuid.uuid4())
    email = f"tester-{user_id[:8]}@example.com"
    profile = db.upsert_profile(user_id=user_id, email=email, name="Test User")
    return {
        "id": profile["id"],
        "name": profile["name"],
        "email": profile["email"],
        "created_at": profile.get("created_at"),
    }


@pytest.fixture
def service(settings, db, stub_github, test_user) -> AnalysisService:
    """An AnalysisService wired to a mock provider and a stubbed GitHub."""
    return AnalysisService(
        settings=settings,
        provider=MockProvider(),
        github=stub_github,  # type: ignore[arg-type]
        runs=RunStore(db),
        reports=ReportStore(db),
        user_id=test_user["id"],
    )


@pytest.fixture
def client(settings, service, stub_github, db, test_user):
    """A FastAPI TestClient with dependencies overridden (no real network).

    The signed-in user is overridden to the real test user row, so ownership
    checks still run against the database.
    """
    from app.api import dependencies as dep
    from app.main import create_app
    from fastapi.testclient import TestClient

    app = create_app()
    app.dependency_overrides[dep.get_analysis_service] = lambda: service
    app.dependency_overrides[dep.get_github_client] = lambda: stub_github
    app.dependency_overrides[dep.get_report_store] = lambda: ReportStore(db)
    app.dependency_overrides[dep.require_user] = lambda: test_user

    yield TestClient(app)
