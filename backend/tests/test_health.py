"""Tests for the health and system routes."""

from __future__ import annotations


def test_health_returns_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["database_ok"] is True
    assert body["ai_provider"] == "mock"
    assert "api_key" not in str(body).lower() or body.get("github_configured") is False


def test_root_endpoint(client):
    r = client.get("/")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "GitShield"
    assert body["docs"] == "/docs"


def test_meta_endpoint(client):
    r = client.get("/meta")
    assert r.status_code == 200
    body = r.json()
    assert body["ai_provider"] == "mock"
    assert body["github_token_configured"] in (True, False)
    # supported extensions list is present and sorted
    exts = body["supported_source_extensions"]
    assert ".py" in exts
    assert exts == sorted(exts)


def test_health_does_not_leak_secrets(client):
    r = client.get("/health")
    raw = r.text
    assert "sk-" not in raw
    assert "Bearer" not in raw
