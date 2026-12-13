"""Versioned migrations and ownership behavior on SQLite.

Legacy data must survive and stay unowned. A separate PostgreSQL test runs only
when ``GITSHIELD_TEST_POSTGRES_URL`` points at a disposable database.
"""

from __future__ import annotations

import os
import sqlite3
import uuid

import pytest
from app.storage.database import Database


def _legacy_db(path: str) -> None:
    """Create a pre-auth GitShield database (no user_id, with bcrypt tables)."""
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE users (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE sessions (
            token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL,
            created_at TEXT NOT NULL, expires_at TEXT NOT NULL
        );
        CREATE TABLE runtime_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE analysis_runs (
            id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL,
            branch TEXT NOT NULL DEFAULT 'main', status TEXT NOT NULL DEFAULT 'pending',
            plan_json TEXT, error TEXT, report_id TEXT, started_at TEXT,
            finished_at TEXT, created_at TEXT NOT NULL
        );
        CREATE TABLE reports (
            id TEXT PRIMARY KEY, analysis_id TEXT, repository TEXT NOT NULL,
            branch TEXT NOT NULL, commit_sha TEXT, generated_at TEXT NOT NULL,
            ai_provider TEXT NOT NULL DEFAULT 'mock', report_json TEXT NOT NULL,
            markdown_path TEXT, created_at TEXT NOT NULL
        );
        INSERT INTO users VALUES ('old-user', 'Old', 'old@example.com', '$2b$hash', '2025-01-01');
        INSERT INTO runtime_settings VALUES ('ai_provider', 'mock');
        INSERT INTO analysis_runs (id, owner, name, created_at)
            VALUES ('old-run', 'legacy', 'repo', '2025-01-01');
        INSERT INTO reports (id, repository, branch, generated_at, report_json, created_at)
            VALUES ('old-report', 'legacy/repo', 'main', '2025-01-01', '{}', '2025-01-01');
        """
    )
    conn.commit()
    conn.close()


def test_fresh_database_has_versions_and_tables(tmp_path):
    db = Database(str(tmp_path / "fresh.db"))
    conn = sqlite3.connect(tmp_path / "fresh.db")
    versions = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    db.close()

    assert versions == {
        "001_core_schema",
        "002_user_ownership",
        "003_profiles",
        "004_user_credentials",
    }
    assert {"profiles", "analysis_runs", "reports", "user_settings", "user_credentials"} <= tables
    assert "schema_migrations" in tables

    # Re-opening is idempotent.
    again = Database(str(tmp_path / "fresh.db"))
    assert again.get_profile("missing") is None
    again.close()


def test_legacy_rows_are_preserved_and_unowned(tmp_path):
    path = str(tmp_path / "legacy.db")
    _legacy_db(path)

    db = Database(path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    assert "user_id" in {r["name"] for r in conn.execute("PRAGMA table_info(reports)")}
    assert "user_id" in {r["name"] for r in conn.execute("PRAGMA table_info(analysis_runs)")}
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 1
    assert db.get_report("old-report")["user_id"] is None
    assert conn.execute("SELECT COUNT(*) FROM reports WHERE user_id IS NULL").fetchone()[0] == 1
    conn.close()
    db.close()

    # The legacy users table is not turned into profiles automatically.
    db = Database(path)
    assert db.get_profile("old-user") is None
    db.close()


def test_profile_upsert_is_scoped_by_supabase_id(tmp_path):
    db = Database(str(tmp_path / "profiles.db"))
    user_id = str(uuid.uuid4())
    created = db.upsert_profile(user_id=user_id, email="a@example.com", name="A")
    assert created["id"] == user_id
    updated = db.upsert_profile(user_id=user_id, email="b@example.com", name="B")
    assert updated["email"] == "b@example.com"
    assert updated["name"] == "B"
    assert db.get_profile(user_id)["name"] == "B"
    db.close()


@pytest.mark.skipif(
    not os.environ.get("GITSHIELD_TEST_POSTGRES_URL"),
    reason="set GITSHIELD_TEST_POSTGRES_URL to a disposable PostgreSQL database",
)
def test_postgres_database_roundtrip():
    url = os.environ["GITSHIELD_TEST_POSTGRES_URL"]
    db = Database(url)
    assert db.dialect == "postgresql"

    suffix = uuid.uuid4().hex[:10]
    user_id = str(uuid.uuid4())
    db.upsert_profile(user_id=user_id, email=f"pg-{suffix}@example.com", name="PG User")
    db.set_user_setting(user_id, "ai_provider", "groq")
    assert db.get_user_setting(user_id, "ai_provider") == "groq"

    db.create_run(
        {"id": f"run-{suffix}", "user_id": user_id, "owner": "o", "name": "n"}
    )
    assert db.list_runs(user_id=user_id)[0]["id"] == f"run-{suffix}"

    db.save_report(
        {"id": f"rep-{suffix}", "repository": "o/n", "branch": "main"},
        user_id=user_id,
    )
    assert db.get_report(f"rep-{suffix}", user_id=user_id) is not None
    assert db.get_report(f"rep-{suffix}", user_id="someone-else") is None
    db.close()
