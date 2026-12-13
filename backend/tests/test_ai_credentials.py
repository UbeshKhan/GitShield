"""Per-user AI credentials and provider-selection tests."""

from __future__ import annotations

import app.config as cfg
import pytest
from app.auth import supabase as supabase_auth
from app.llm.base import LLMResult, ProviderUnavailableError
from app.llm.factory import build_provider
from app.services.user_credentials import get_stored_credential
from app.storage import database as db_module
from fastapi.testclient import TestClient

from tests.auth_utils import SECRET, bearer, make_token

ALICE = "12121212-1212-4212-8212-121212121212"
BOB = "34343434-3434-4434-8434-343434343434"
ALICE_KEY = "sk-alice-private-gemini-key"
BOB_KEY = "gsk-bob-private-groq-key"


def _auth(user_id: str, email: str) -> dict[str, str]:
    return bearer(make_token(sub=user_id, email=email, name="User"))


@pytest.fixture()
def ai_app(tmp_path, monkeypatch):
    monkeypatch.setenv("GITSHIELD_DATABASE_PATH", str(tmp_path / "ai.db"))
    monkeypatch.setenv("GITSHIELD_REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setenv("GITSHIELD_APP_ENV", "test")
    monkeypatch.setenv("GITSHIELD_AI_PROVIDER", "adaption")
    monkeypatch.setenv("GITSHIELD_ADAPTION_API_KEY", "test-adaption-key")
    monkeypatch.setenv(
        "GITSHIELD_CREDENTIAL_ENCRYPTION_KEY", "test-credential-encryption-key"
    )
    monkeypatch.setenv("GITSHIELD_GITHUB_TOKEN", "")
    monkeypatch.delenv("GITSHIELD_API_AUTH_KEY", raising=False)
    monkeypatch.delenv("GITSHIELD_SUPABASE_URL", raising=False)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    cfg.get_settings.cache_clear()
    db_module.init_db(path=str(tmp_path / "ai.db"))
    supabase_auth.clear_jwks_cache()

    from app.main import create_app

    app = create_app()
    yield app, db_module.get_db()
    cfg.get_settings.cache_clear()
    supabase_auth.clear_jwks_cache()


@pytest.fixture()
def client(ai_app):
    return TestClient(ai_app[0])


def test_default_provider_is_adaption(client):
    r = client.get("/settings", headers=_auth(ALICE, "alice@example.com"))
    assert r.status_code == 200
    body = r.json()
    assert body["ai_provider"] == "adaption"
    assert body["effective_provider"] == "adaption"
    assert body["ai_model"] == "deepseek-v4-flash"
    assert body["adaption_configured"] is True


def test_real_provider_without_key_never_falls_back_to_mock():
    from app.config import Settings

    s = Settings(
        _env_file=None,
        ai_provider="gemini",
        gemini_api_key=None,
        groq_api_key=None,
        database_path=":memory:",
        reports_dir="reports",
    )
    with pytest.raises(ProviderUnavailableError, match="Gemini"):
        build_provider(s)


def test_gemini_key_is_encrypted_and_scoped_to_owner(client, ai_app):
    a_headers = _auth(ALICE, "alice@example.com")
    b_headers = _auth(BOB, "bob@example.com")

    saved = client.put(
        "/settings/credentials",
        json={"provider": "gemini", "api_key": ALICE_KEY},
        headers=a_headers,
    )
    assert saved.status_code == 200
    assert ALICE_KEY not in saved.text
    assert "api_key" not in saved.text
    assert saved.json()["gemini_configured"] is True

    # User B can neither read nor overwrite Alice's key.
    b_settings = client.get("/settings", headers=b_headers).json()
    assert b_settings["gemini_configured"] is False
    assert ALICE_KEY not in client.get("/settings", headers=b_headers).text

    db = ai_app[1]
    token = db.get_user_credential(ALICE, "gemini")
    assert token and ALICE_KEY not in token
    assert get_stored_credential(db, cfg.get_settings(), ALICE, "gemini") == ALICE_KEY
    assert db.get_user_credential(BOB, "gemini") is None

    bob_saved = client.put(
        "/settings/credentials",
        json={"provider": "gemini", "api_key": "sk-bob-private-gemini-key"},
        headers=b_headers,
    )
    assert bob_saved.status_code == 200
    assert get_stored_credential(db, cfg.get_settings(), ALICE, "gemini") == ALICE_KEY
    assert (
        get_stored_credential(db, cfg.get_settings(), BOB, "gemini")
        == "sk-bob-private-gemini-key"
    )


def test_user_can_remove_only_their_own_credential(client, ai_app):
    a_headers = _auth(ALICE, "alice@example.com")
    b_headers = _auth(BOB, "bob@example.com")
    client.put(
        "/settings/credentials",
        json={"provider": "gemini", "api_key": ALICE_KEY},
        headers=a_headers,
    )
    client.put(
        "/settings/credentials",
        json={"provider": "gemini", "api_key": "sk-bob-private-gemini-key"},
        headers=b_headers,
    )

    removed = client.delete("/settings/credentials/gemini", headers=a_headers)
    assert removed.status_code == 200
    assert removed.json()["gemini_configured"] is False
    assert ALICE_KEY not in removed.text

    db = ai_app[1]
    assert db.get_user_credential(ALICE, "gemini") is None
    assert db.get_user_credential(BOB, "gemini") is not None
    assert client.get("/settings", headers=b_headers).json()["gemini_configured"] is True

    # Removing an already-absent key is safe and idempotent.
    again = client.delete("/settings/credentials/gemini", headers=a_headers)
    assert again.status_code == 200
    assert again.json()["gemini_configured"] is False


def test_cannot_remove_adaption_key(client):
    headers = _auth(ALICE, "alice@example.com")
    r = client.delete("/settings/credentials/adaption", headers=headers)
    assert r.status_code == 422
    assert "managed by the backend" in r.text
    assert client.get("/settings", headers=headers).json()["adaption_configured"] is True


def test_user_cannot_save_adaption_key(client):
    r = client.put(
        "/settings/credentials",
        json={"provider": "adaption", "api_key": "should-not-be-accepted"},
        headers=_auth(ALICE, "alice@example.com"),
    )
    assert r.status_code == 422


def test_provider_switching_and_missing_credentials(client):
    a_headers = _auth(ALICE, "alice@example.com")
    b_headers = _auth(BOB, "bob@example.com")

    client.put(
        "/settings/credentials",
        json={"provider": "gemini", "api_key": ALICE_KEY},
        headers=a_headers,
    )
    selected = client.put(
        "/settings", json={"ai_provider": "gemini"}, headers=a_headers
    )
    assert selected.status_code == 200
    assert selected.json()["effective_provider"] == "gemini"
    assert selected.json()["gemini_configured"] is True

    # Switching to Groq without a Groq key keeps the real error visible: no
    # mock fallback is reported, and the Gemini key remains saved.
    switched = client.put("/settings", json={"ai_provider": "groq"}, headers=a_headers)
    assert switched.json()["ai_provider"] == "groq"
    assert switched.json()["effective_provider"] == "groq"
    assert switched.json()["groq_configured"] is False
    assert switched.json()["gemini_configured"] is True

    # Alice's selection does not change Bob's default.
    bob_settings = client.get("/settings", headers=b_headers).json()
    assert bob_settings["ai_provider"] == "adaption"


def test_test_connection_uses_saved_key_without_exposing_it(client, monkeypatch):
    from app.api.routes import settings as settings_routes

    headers = _auth(ALICE, "alice@example.com")
    client.put(
        "/settings/credentials",
        json={"provider": "gemini", "api_key": ALICE_KEY},
        headers=headers,
    )

    captured: dict[str, str | None] = {}

    class FakeProvider:
        name = "gemini"
        model = "fake-gemini"

        def complete(self, system, user, *, max_tokens=2048):
            return LLMResult(text="OK", provider=self.name, model=self.model)

        def close(self):
            return None

    def fake_build(settings, name=None, api_key=None):
        captured["name"] = name
        captured["key"] = api_key
        return FakeProvider()

    monkeypatch.setattr(settings_routes, "build_provider", fake_build)

    r = client.post(
        "/settings/test",
        json={"ai_provider": "gemini"},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert captured == {"name": "gemini", "key": ALICE_KEY}
    assert ALICE_KEY not in r.text


def test_test_connection_reports_missing_key(client):
    r = client.post(
        "/settings/test",
        json={"ai_provider": "groq"},
        headers=_auth(ALICE, "alice@example.com"),
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "no Groq API key" in body["message"]


def test_credentials_endpoints_require_auth(client):
    assert client.put(
        "/settings/credentials",
        json={"provider": "gemini", "api_key": ALICE_KEY},
    ).status_code == 401
    assert client.post(
        "/settings/test", json={"ai_provider": "adaption"}
    ).status_code == 401
    assert client.delete("/settings/credentials/gemini").status_code == 401
