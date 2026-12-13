"""GitShield persistence.

Two dialects are supported behind one small interface:

- **SQLite** (default local development, ``GITSHIELD_DATABASE_PATH``);
- **PostgreSQL** (Supabase production, ``DATABASE_URL``).

The schema is created and upgraded by explicit, versioned migrations recorded
in ``schema_migrations``. Existing rows are never deleted or reassigned: the
ownership column on old runs/reports stays ``NULL`` and user-scoped queries
cannot see those rows.

All SQL uses bound parameters. The PostgreSQL driver is imported lazily so a
SQLite-only install still starts without it.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from datetime import UTC, datetime
from typing import Any

from ..config import Settings, get_settings

logger = logging.getLogger(__name__)

_SCHEMA_MIGRATIONS = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL
);
"""

# Core tables. ``user_id`` is included for fresh databases; the ownership
# migration adds it to databases created by older GitShield releases.
_CORE_TABLES = """
CREATE TABLE IF NOT EXISTS user_settings (
    user_id TEXT NOT NULL,
    key     TEXT NOT NULL,
    value   TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);

CREATE TABLE IF NOT EXISTS runtime_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_runs (
    id            TEXT PRIMARY KEY,
    user_id       TEXT,
    owner         TEXT NOT NULL,
    name          TEXT NOT NULL,
    branch        TEXT NOT NULL DEFAULT 'main',
    status        TEXT NOT NULL DEFAULT 'pending',
    plan_json     TEXT,
    error         TEXT,
    report_id     TEXT,
    started_at    TEXT,
    finished_at   TEXT,
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runs_repo ON analysis_runs (owner, name);

CREATE TABLE IF NOT EXISTS reports (
    id             TEXT PRIMARY KEY,
    user_id        TEXT,
    analysis_id    TEXT,
    repository     TEXT NOT NULL,
    branch         TEXT NOT NULL,
    commit_sha     TEXT,
    generated_at   TEXT NOT NULL,
    ai_provider    TEXT NOT NULL DEFAULT 'mock',
    report_json    TEXT NOT NULL,
    markdown_path  TEXT,
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reports_repo ON reports (repository, branch);
"""

# Legacy tables from the retired bcrypt/session implementation. They are kept
# on SQLite so old data is preserved; the application no longer reads them.
_LEGACY_TABLES = """
CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users (email);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (user_id);
"""

_PROFILES_TABLE = """
CREATE TABLE IF NOT EXISTS profiles (
    id         TEXT PRIMARY KEY,
    email      TEXT NOT NULL UNIQUE,
    name       TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_profiles_email ON profiles (email);
"""

# Per-user Gemini/Groq keys. Only ciphertext is stored here; the API never
# returns the value. Adaption's project key stays in the backend environment.
_CREDENTIALS_TABLE = """
CREATE TABLE IF NOT EXISTS user_credentials (
    user_id       TEXT NOT NULL,
    provider      TEXT NOT NULL,
    encrypted_key TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    PRIMARY KEY (user_id, provider)
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _normalize_url(value: str) -> str:
    """Turn a plain SQLite path into a URL; keep PostgreSQL URLs as given."""
    raw = str(value).strip()
    if raw.startswith("postgres://"):
        return "postgresql://" + raw[len("postgres://") :]
    if raw.startswith("sqlite:///"):
        return raw[len("sqlite:///") :]
    return raw


class Database:
    """A single connection guarded by a lock.

    SQLite keeps the historical WAL/busy-timeout behavior. PostgreSQL uses
    ``psycopg`` with dictionary rows and the same bound-parameter calls.
    """

    _DB_LOCK_RETRIES = 5
    _DB_LOCK_SLEEP = 0.1

    def __init__(self, path: str) -> None:
        self.path = str(path)
        self.url = _normalize_url(path)
        self.dialect = (
            "postgresql"
            if self.url.startswith(("postgresql://", "postgresql+psycopg://"))
            else "sqlite"
        )
        self._lock = threading.Lock()

        if self.dialect == "postgresql":
            try:
                import psycopg
                from psycopg.rows import dict_row
            except ImportError as exc:  # pragma: no cover - dependency is declared
                raise RuntimeError(
                    "PostgreSQL support needs psycopg. Install psycopg[binary]."
                ) from exc
            dsn = self.url.replace("postgresql+psycopg://", "postgresql://", 1)
            self._conn = psycopg.connect(dsn, row_factory=dict_row)
            self._sqlite = None
        else:
            parent = os.path.dirname(self.url)
            if parent:
                os.makedirs(parent, exist_ok=True)
            self._sqlite = sqlite3.connect(self.url, check_same_thread=False)
            self._sqlite.row_factory = sqlite3.Row
            self._sqlite.execute("PRAGMA journal_mode=WAL;")
            self._sqlite.execute("PRAGMA busy_timeout = 30000")
            self._conn = self._sqlite

        self._run_migrations()

    # ------------------------------------------------------------------ #
    # Migrations
    # ------------------------------------------------------------------ #
    def _run_migrations(self) -> None:
        self._exec(_SCHEMA_MIGRATIONS)
        applied = {row["version"] for row in self._query("SELECT version FROM schema_migrations")}

        if "001_core_schema" not in applied:
            for statement in self._split(_CORE_TABLES):
                self._exec(statement)
            # SQLite keeps the retired account tables so no old data is lost.
            if self.dialect == "sqlite":
                for statement in self._split(_LEGACY_TABLES):
                    self._exec(statement)
            self._mark_applied("001_core_schema")

        if "002_user_ownership" not in applied:
            for table in ("analysis_runs", "reports"):
                if not self._column_exists(table, "user_id"):
                    self._exec(f"ALTER TABLE {table} ADD COLUMN user_id TEXT")
                self._exec(
                    f"CREATE INDEX IF NOT EXISTS idx_{table}_user ON {table} (user_id)"
                )
            self._mark_applied("002_user_ownership")

        if "003_profiles" not in applied:
            for statement in self._split(_PROFILES_TABLE):
                self._exec(statement)
            self._mark_applied("003_profiles")

        if "004_user_credentials" not in applied:
            for statement in self._split(_CREDENTIALS_TABLE):
                self._exec(statement)
            self._mark_applied("004_user_credentials")

    @staticmethod
    def _split(script: str) -> list[str]:
        return [stmt.strip() for stmt in script.split(";") if stmt.strip()]

    def _mark_applied(self, version: str) -> None:
        self._exec(
            "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?) "
            "ON CONFLICT(version) DO NOTHING",
            (version, _now()),
        )

    def _column_exists(self, table: str, column: str) -> bool:
        if self.dialect == "sqlite":
            rows = self._query(f"PRAGMA table_info({table})")
            return any(row["name"] == column for row in rows)
        rows = self._query(
            "SELECT 1 AS present FROM information_schema.columns "
            "WHERE table_name = ? AND column_name = ?",
            (table, column),
        )
        return bool(rows)

    # -- users and sessions (legacy, no longer used for authentication) --- #
    def create_user(self, *, user_id: str, name: str, email: str, password_hash: str) -> None:
        self._exec(
            """INSERT INTO users (id, name, email, password_hash, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (user_id, name, email, password_hash, _now()),
        )

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        rows = self._query("SELECT * FROM users WHERE email = ?", (email,))
        return dict(rows[0]) if rows else None

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        rows = self._query("SELECT * FROM users WHERE id = ?", (user_id,))
        return dict(rows[0]) if rows else None

    def create_session(self, *, token_hash: str, user_id: str, expires_at: str) -> None:
        self._exec(
            """INSERT INTO sessions (token_hash, user_id, created_at, expires_at)
               VALUES (?, ?, ?, ?)""",
            (token_hash, user_id, _now(), expires_at),
        )

    def get_session(self, token_hash: str) -> dict[str, Any] | None:
        rows = self._query("SELECT * FROM sessions WHERE token_hash = ?", (token_hash,))
        return dict(rows[0]) if rows else None

    def delete_session(self, token_hash: str) -> None:
        self._exec("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))

    def delete_expired_sessions(self, now_iso: str) -> None:
        self._exec("DELETE FROM sessions WHERE expires_at <= ?", (now_iso,))

    # -- Supabase profiles ------------------------------------------------ #
    def get_profile(self, user_id: str) -> dict[str, Any] | None:
        rows = self._query("SELECT * FROM profiles WHERE id = ?", (user_id,))
        return dict(rows[0]) if rows else None

    def upsert_profile(self, *, user_id: str, email: str, name: str | None) -> dict[str, Any]:
        """Create or refresh the local profile for a verified Supabase user."""
        self._exec(
            """INSERT INTO profiles (id, email, name, created_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                   email = excluded.email,
                   name = excluded.name""",
            (user_id, email, name, _now()),
        )
        profile = self.get_profile(user_id)
        if profile is None:  # pragma: no cover - defensive
            raise RuntimeError("profile upsert did not persist")
        return profile

    # -- per-user settings ------------------------------------------------- #
    def get_user_setting(self, user_id: str, key: str) -> str | None:
        rows = self._query(
            "SELECT value FROM user_settings WHERE user_id = ? AND key = ?", (user_id, key)
        )
        return rows[0]["value"] if rows else None

    def set_user_setting(self, user_id: str, key: str, value: str) -> None:
        self._exec(
            """INSERT INTO user_settings (user_id, key, value) VALUES (?, ?, ?)
               ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value""",
            (user_id, key, value),
        )

    # -- per-user AI credentials ------------------------------------------ #
    def get_user_credential(self, user_id: str, provider: str) -> str | None:
        """Return the encrypted credential for one user/provider, or None."""
        rows = self._query(
            "SELECT encrypted_key FROM user_credentials WHERE user_id = ? AND provider = ?",
            (user_id, provider),
        )
        return rows[0]["encrypted_key"] if rows else None

    def has_user_credential(self, user_id: str, provider: str) -> bool:
        rows = self._query(
            "SELECT 1 AS present FROM user_credentials WHERE user_id = ? AND provider = ?",
            (user_id, provider),
        )
        return bool(rows)

    def set_user_credential(self, user_id: str, provider: str, encrypted_key: str) -> None:
        now = _now()
        self._exec(
            """INSERT INTO user_credentials
               (user_id, provider, encrypted_key, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(user_id, provider) DO UPDATE SET
                   encrypted_key = excluded.encrypted_key,
                   updated_at = excluded.updated_at""",
            (user_id, provider, encrypted_key, now, now),
        )

    def delete_user_credential(self, user_id: str, provider: str) -> None:
        self._exec(
            "DELETE FROM user_credentials WHERE user_id = ? AND provider = ?",
            (user_id, provider),
        )

    # -- helpers ---------------------------------------------------------- #
    def _exec(self, sql: str, params: tuple[Any, ...] = ()) -> Any:
        if self.dialect == "postgresql":
            query = sql.replace("?", "%s")
            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute(query, params)
                self._conn.commit()
                return cursor

        for attempt in range(self._DB_LOCK_RETRIES):
            try:
                with self._lock:
                    cur = self._conn.execute(sql, params)
                    self._conn.commit()
                    return cur
            except sqlite3.OperationalError as exc:
                if "locked" in str(exc).lower() and attempt < self._DB_LOCK_RETRIES - 1:
                    sleep_s = self._DB_LOCK_SLEEP * (attempt + 1)
                    logger.warning(
                        "Database locked (attempt %d/%d); retrying in %.2fs",
                        attempt + 1,
                        self._DB_LOCK_RETRIES,
                        sleep_s,
                    )
                    time.sleep(sleep_s)
                    continue
                raise
        raise RuntimeError("unreachable: _exec lock-retry loop exited")

    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[Any]:
        """Execute a read query with lock-retry behavior."""
        if self.dialect == "postgresql":
            query = sql.replace("?", "%s")
            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute(query, params)
                return cursor.fetchall()

        for attempt in range(self._DB_LOCK_RETRIES):
            try:
                with self._lock:
                    return self._conn.execute(sql, params).fetchall()
            except sqlite3.OperationalError as exc:
                if "locked" in str(exc).lower() and attempt < self._DB_LOCK_RETRIES - 1:
                    sleep_s = self._DB_LOCK_SLEEP * (attempt + 1)
                    logger.warning(
                        "Database locked during query (attempt %d/%d); retrying in %.2fs",
                        attempt + 1,
                        self._DB_LOCK_RETRIES,
                        sleep_s,
                    )
                    time.sleep(sleep_s)
                    continue
                raise
        raise RuntimeError("unreachable: _query lock-retry loop exited")

    def close(self) -> None:
        self._conn.close()

    # -- runtime settings -------------------------------------------------- #
    def get_setting(self, key: str) -> str | None:
        rows = self._query("SELECT value FROM runtime_settings WHERE key = ?", (key,))
        return rows[0]["value"] if rows else None

    def set_setting(self, key: str, value: str) -> None:
        self._exec(
            """INSERT INTO runtime_settings (key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (key, value),
        )

    # -- analysis runs ---------------------------------------------------- #
    def create_run(self, run: dict[str, Any]) -> None:
        self._exec(
            """INSERT INTO analysis_runs
               (id, user_id, owner, name, branch, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                run["id"],
                run.get("user_id"),
                run["owner"],
                run["name"],
                run.get("branch", "main"),
                run.get("status", "pending"),
                _now(),
            ),
        )

    def update_run_status(
        self,
        run_id: str,
        status: str,
        *,
        plan: Any | None = None,
        error: str | None = None,
        report_id: str | None = None,
        started: bool = False,
        finished: bool = False,
    ) -> None:
        sets = ["status = ?"]
        params: list[Any] = [status]
        if plan is not None:
            sets.append("plan_json = ?")
            params.append(
                plan.model_dump_json() if hasattr(plan, "model_dump_json") else json.dumps(plan)
            )
        if error is not None:
            sets.append("error = ?")
            params.append(error)
        if report_id is not None:
            sets.append("report_id = ?")
            params.append(report_id)
        if started:
            sets.append("started_at = ?")
            params.append(_now())
        if finished:
            sets.append("finished_at = ?")
            params.append(_now())
        params.append(run_id)
        self._exec(f"UPDATE analysis_runs SET {', '.join(sets)} WHERE id = ?", tuple(params))

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        rows = self._query("SELECT * FROM analysis_runs WHERE id = ?", (run_id,))
        if not rows:
            return None
        return _row_to_run(rows[0])

    def list_runs(
        self,
        owner: str | None = None,
        name: str | None = None,
        limit: int = 100,
        user_id: str | None = None,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM analysis_runs WHERE 1=1"
        params: list[Any] = []
        if user_id is not None:
            sql += " AND user_id = ?"
            params.append(user_id)
        if owner:
            sql += " AND owner = ?"
            params.append(owner)
        if name:
            sql += " AND name = ?"
            params.append(name)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        return [_row_to_run(r) for r in self._query(sql, tuple(params))]

    # -- reports --------------------------------------------------------- #
    def save_report(
        self,
        report: dict[str, Any],
        *,
        analysis_id: str | None = None,
        markdown_path: str | None = None,
        user_id: str | None = None,
    ) -> None:
        self._exec(
            """INSERT INTO reports
               (id, user_id, analysis_id, repository, branch, commit_sha, generated_at,
                ai_provider, report_json, markdown_path, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                report["id"],
                user_id,
                analysis_id,
                report["repository"],
                report.get("branch", "main"),
                report.get("commit_sha"),
                report.get("generated_at") or _now(),
                report.get("ai_provider", "mock"),
                json.dumps(report),
                markdown_path,
                _now(),
            ),
        )

    def get_report(self, report_id: str, user_id: str | None = None) -> dict[str, Any] | None:
        if user_id is None:
            rows = self._query("SELECT * FROM reports WHERE id = ?", (report_id,))
        else:
            rows = self._query(
                "SELECT * FROM reports WHERE id = ? AND user_id = ?", (report_id, user_id)
            )
        if not rows:
            return None
        r = rows[0]
        data = json.loads(r["report_json"])
        data["id"] = r["id"]
        data["markdown_path"] = r["markdown_path"]
        data["user_id"] = r["user_id"]
        return data

    def list_reports(
        self,
        repository: str | None = None,
        limit: int = 100,
        user_id: str | None = None,
    ) -> list[dict[str, Any]]:
        sql = (
            "SELECT id, repository, branch, generated_at, ai_provider, "
            "analysis_id, created_at FROM reports"
        )
        params: list[Any] = []
        conditions: list[str] = []
        if user_id is not None:
            conditions.append("user_id = ?")
            params.append(user_id)
        if repository:
            conditions.append("repository = ?")
            params.append(repository)
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        return [dict(r) for r in self._query(sql, tuple(params))]


def _row_to_run(row: Any) -> dict[str, Any]:
    d = dict(row)
    plan_json = d.pop("plan_json", None)
    if plan_json:
        try:
            d["plan"] = json.loads(plan_json)
        except json.JSONDecodeError:
            d["plan"] = None
    else:
        d["plan"] = None
    return d


# -- module-level singleton --------------------------------------------- #
_instance: Database | None = None
_instance_lock = threading.Lock()


def init_db(
    settings: Settings | None = None,
    path: str | None = None,
    url: str | None = None,
) -> Database:
    """Create (or reuse) the module-level database instance."""
    global _instance
    with _instance_lock:
        if _instance is None or path is not None or url is not None:
            target = url or path or (settings or get_settings()).storage_url()
            _instance = Database(target)
        return _instance


def get_db() -> Database:
    """Return the module-level database, initialising on first use."""
    return init_db()
