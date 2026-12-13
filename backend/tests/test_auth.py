"""Supabase authentication, profile mapping and multi-user isolation tests.

The backend verifies signed access tokens. Tests sign HS256 tokens with a
development secret. No network, no passwords and no custom sessions.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

import app.config as cfg
from app.auth import supabase as supabase_auth
from app.models import AnalysisRun
from app.services import build_report_from_finding_dicts
from app.storage import ReportStore, RunStore
from app.storage import database as db_module
from tests.auth_utils import SECRET, bearer, make_token


@pytest.fixture()
def auth_app(tmp_path, monkeypatch):
    monkeypatch.setenv("GITSHIELD_DATABASE_PATH", str(tmp_path / "auth.db"))
    monkeypatch.setenv("GITSHIELD_REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setenv("GITSHIELD_APP_ENV", "test")
    monkeypatch.setenv("GITSHIELD_GITHUB_TOKEN", "")
    monkeypatch.delenv("GITSHIELD_API_AUTH_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    cfg.get_settings.cache_clear()
    db_module.init_db(path=str(tmp_path / "auth.db"))
    supabase_auth.clear_jwks_cache()

    from app.main import create_app

    app = create_app()
    yield app, db_module.get_db()
    cfg.get_settings.cache_clear()
    supabase_auth.clear_jwks_cache()


@pytest.fixture()
def client_a(auth_app):
    return TestClient(auth_app[0])


@pytest.fixture()
def client_b(auth_app):
    return TestClient(auth_app[0])


def _auth(user_id: str, email: str, name: str = "User") -> dict[str, str]:
    return bearer(make_token(sub=user_id, email=email, name=name))


# --------------------------------------------------------------------- #
# Token verification
# --------------------------------------------------------------------- #
def test_protected_route_requires_a_token(client_a):
    r = client_a.get("/reports")
    assert r.status_code == 401
    assert r.json()["detail"] == "Not authenticated"


def test_shared_api_key_header_is_not_a_login(client_a):
    r = client_a.get("/reports", headers={"X-API-KEY": "anything"})
    assert r.status_code == 401


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        make_token(sub="u1", email="u1@example.com", secret="wrong-secret"),
        make_token(sub="u1", email="u1@example.com", audience="anon"),
        make_token(sub="u1", email="u1@example.com", role="anon"),
        make_token(sub="u1", email="u1@example.com", expires_in=-60),
    ],
)
def test_invalid_tokens_are_rejected(client_a, token):
    assert client_a.get("/reports", headers=bearer(token)).status_code == 401


def test_valid_token_creates_and_returns_profile(client_a, auth_app):
    headers = _auth("11111111-1111-4111-8111-111111111111", "alice@example.com", "Alice")
    r = client_a.get("/auth/me", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["authenticated"] is True
    assert body["user"] == {
        "id": "11111111-1111-4111-8111-111111111111",
        "email": "alice@example.com",
        "name": "Alice",
    }
    assert "password" not in r.text.lower()
    assert "token" not in r.text.lower()

    profile = auth_app[1].get_profile("11111111-1111-4111-8111-111111111111")
    assert profile["email"] == "alice@example.com"
    assert profile["name"] == "Alice"


def test_profile_reflects_updated_metadata(client_a, auth_app):
    user_id = "22222222-2222-4222-8222-222222222222"
    client_a.get("/auth/me", headers=_auth(user_id, "old@example.com", "Old Name"))
    r = client_a.get("/auth/me", headers=_auth(user_id, "new@example.com", "New Name"))
    assert r.json()["user"]["email"] == "new@example.com"
    assert r.json()["user"]["name"] == "New Name"
    assert auth_app[1].get_profile(user_id)["email"] == "new@example.com"


def test_me_without_token_is_false_not_an_error(client_a):
    r = client_a.get("/auth/me")
    assert r.status_code == 200
    assert r.json() == {"authenticated": False, "user": None}


def test_token_without_subject_is_rejected(client_a):
    now = int(time.time())
    token = jwt.encode(
        {"email": "x@example.com", "aud": "authenticated", "iat": now, "exp": now + 60},
        SECRET,
        algorithm="HS256",
    )
    assert client_a.get("/reports", headers=bearer(token)).status_code == 401


def test_issuer_is_checked_when_supabase_url_is_set(auth_app, monkeypatch):
    monkeypatch.setenv("GITSHIELD_SUPABASE_URL", "https://example.supabase.co")
    cfg.get_settings.cache_clear()
    client = TestClient(auth_app[0])
    token = make_token(sub="u1", email="u1@example.com")
    assert client.get("/reports", headers=bearer(token)).status_code == 401

    good = make_token(
        sub="u1",
        email="u1@example.com",
        issuer="https://example.supabase.co/auth/v1",
    )
    assert client.get("/reports", headers=bearer(good)).status_code == 200


def test_asymmetric_jwks_token_is_verified(client_a, monkeypatch):
    """RS256 tokens are verified against a real HTTP JWKS endpoint."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update({"kid": "test-kid", "use": "sig", "alg": "RS256"})
    jwks_body = json.dumps({"keys": [jwk]}).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - http.server contract
            if self.path == "/auth/v1/.well-known/jwks.json":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(jwks_body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *args):  # silence the test server
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        monkeypatch.setenv("GITSHIELD_SUPABASE_URL", base)
        cfg.get_settings.cache_clear()
        supabase_auth.clear_jwks_cache()

        now = int(time.time())
        payload = {
            "sub": "33333333-3333-4333-8333-333333333333",
            "email": "rsa@example.com",
            "role": "authenticated",
            "aud": "authenticated",
            "iat": now,
            "exp": now + 300,
            "iss": f"{base}/auth/v1",
            "user_metadata": {"name": "RSA User"},
        }
        token = jwt.encode(payload, key, algorithm="RS256", headers={"kid": "test-kid"})
        r = client_a.get("/auth/me", headers=bearer(token))
        assert r.status_code == 200
        assert r.json()["user"]["email"] == "rsa@example.com"
    finally:
        server.shutdown()
        server.server_close()
        monkeypatch.undo()
        cfg.get_settings.cache_clear()
        supabase_auth.clear_jwks_cache()


# --------------------------------------------------------------------- #
# Data isolation
# --------------------------------------------------------------------- #
def test_reports_are_isolated_between_users(client_a, client_b, auth_app):
    a_id, b_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    a_headers = _auth(a_id, "a@example.com", "A")
    b_headers = _auth(b_id, "b@example.com", "B")
    # Create both profiles through the API.
    assert client_a.get("/reports", headers=a_headers).status_code == 200
    assert client_b.get("/reports", headers=b_headers).status_code == 200

    report = build_report_from_finding_dicts(
        repository="alice/private-repo",
        raw_findings=[
            {
                "title": "Hardcoded credential",
                "file_path": "app.py",
                "line_number": 1,
                "severity": "high",
                "category": "security",
            }
        ],
    )
    ReportStore(auth_app[1]).save(report, user_id=a_id)

    own = client_a.get(f"/reports/{report.id}", headers=a_headers)
    assert own.status_code == 200
    assert own.json()["repository"] == "alice/private-repo"

    assert client_b.get(f"/reports/{report.id}", headers=b_headers).status_code == 404
    assert client_b.get(f"/reports/{report.id}/priority", headers=b_headers).status_code == 404
    assert all(row["id"] != report.id for row in client_b.get("/reports", headers=b_headers).json())
    assert any(row["id"] == report.id for row in client_a.get("/reports", headers=a_headers).json())


def test_analysis_runs_are_isolated_between_users(client_a, client_b, auth_app):
    a_id, b_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc", "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
    a_headers = _auth(a_id, "ca@example.com")
    b_headers = _auth(b_id, "cb@example.com")
    client_a.get("/reports", headers=a_headers)
    client_b.get("/reports", headers=b_headers)

    run = AnalysisRun(user_id=a_id, owner="alice", name="repo")
    RunStore(auth_app[1]).save_run(run)

    assert client_a.get(f"/analysis/{run.id}", headers=a_headers).status_code == 200
    assert client_b.get(f"/analysis/{run.id}", headers=b_headers).status_code == 404


def test_legacy_unowned_rows_are_not_visible(client_a, auth_app):
    user_id = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
    headers = _auth(user_id, "legacy@example.com")
    client_a.get("/reports", headers=headers)

    report = build_report_from_finding_dicts(repository="old/legacy", raw_findings=[])
    ReportStore(auth_app[1]).save(report, user_id=None)

    assert client_a.get(f"/reports/{report.id}", headers=headers).status_code == 404
    assert all(row["id"] != report.id for row in client_a.get("/reports", headers=headers).json())


def test_provider_settings_are_per_user(client_a, client_b):
    a_headers = _auth("ffffffff-ffff-4fff-8fff-ffffffffffff", "pa@example.com")
    b_headers = _auth("99999999-9999-4999-8999-999999999999", "pb@example.com")

    a_default = client_a.get("/settings", headers=a_headers).json()
    b_default = client_b.get("/settings", headers=b_headers).json()
    assert a_default["ai_provider"] == b_default["ai_provider"]

    saved = client_a.put("/settings", json={"ai_provider": "groq"}, headers=a_headers)
    assert saved.status_code == 200
    assert client_a.get("/settings", headers=a_headers).json()["ai_provider"] == "groq"
    assert client_b.get("/settings", headers=b_headers).json()["ai_provider"] == b_default["ai_provider"]


def test_settings_require_a_token(client_a):
    assert client_a.get("/settings").status_code == 401
    assert client_a.put("/settings", json={"ai_provider": "groq"}).status_code == 401
