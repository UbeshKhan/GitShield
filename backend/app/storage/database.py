"""SQLite persistence for GitShield.

Uses only the Python standard library — no ORM, no extra services. The
schema is created on demand. All access is read/write against a single
file, which is fine for the intended lightweight deployment.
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

_SCHEMA = """
CREATE TABLE IF NOT EXISTS analysis_runs (
    id            TEXT PRIMARY KEY,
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


def _now() -> str:
    return datetime.now(UTC).isoformat()


class Database:
    """A thin wrapper around a single SQLite connection.

    SQLite connections are not shareable across threads by default, so a
    write lock guards mutation operations. Reads are safe.
    """

    def __init__(self, path: str) -> None:
        self.path = path
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA busy_timeout = 30000")  # 30 seconds
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    # -- helpers ---------------------------------------------------------- #
    _DB_LOCK_RETRIES = 5
    _DB_LOCK_SLEEP = 0.1  # seconds

    def _exec(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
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
        # Unreachable; the loop either returns or raises.
        raise RuntimeError("unreachable: _exec lock-retry loop exited")

    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        """Execute a read query with lock-retry behavior."""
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

    # -- analysis runs ---------------------------------------------------- #
    def create_run(self, run: dict[str, Any]) -> None:
        self._exec(
            """INSERT INTO analysis_runs
               (id, owner, name, branch, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                run["id"],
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
        self, owner: str | None = None, name: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM analysis_runs WHERE 1=1"
        params: list[Any] = []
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
    ) -> None:
        self._exec(
            """INSERT INTO reports
               (id, analysis_id, repository, branch, commit_sha, generated_at,
                ai_provider, report_json, markdown_path, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                report["id"],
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

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        rows = self._query("SELECT * FROM reports WHERE id = ?", (report_id,))
        if not rows:
            return None
        r = rows[0]
        data = json.loads(r["report_json"])
        data["id"] = r["id"]
        data["markdown_path"] = r["markdown_path"]
        return data

    def list_reports(self, repository: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        sql = (
            "SELECT id, repository, branch, generated_at, ai_provider, "
            "analysis_id, created_at FROM reports"
        )
        params: list[Any] = []
        if repository:
            sql += " WHERE repository = ?"
            params.append(repository)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        return [dict(r) for r in self._query(sql, tuple(params))]


def _row_to_run(row: sqlite3.Row) -> dict[str, Any]:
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


def init_db(settings: Settings | None = None, path: str | None = None) -> Database:
    """Create (or reuse) the module-level database instance."""
    global _instance
    with _instance_lock:
        if _instance is None or path is not None:
            db_path = path or (settings or get_settings()).database_path
            _instance = Database(db_path)
        return _instance


def get_db() -> Database:
    """Return the module-level database, initialising on first use."""
    return init_db()
