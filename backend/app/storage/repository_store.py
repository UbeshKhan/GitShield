"""Typed storage for analysis runs and reports.

A thin, intent-revealing layer over :class:`Database`. Keeps callers from
dealing with raw SQL.
"""

from __future__ import annotations

import logging
from typing import Any

from ..models import AnalysisRun, Report
from .database import Database, get_db

logger = logging.getLogger(__name__)


class RunStore:
    """Persist and query analysis runs."""

    def __init__(self, db: Database | None = None) -> None:
        self.db = db or get_db()

    def save_run(self, run: AnalysisRun) -> None:
        payload = run.model_dump()
        self.db.create_run(payload)

    def update(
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
        self.db.update_run_status(
            run_id,
            status,
            plan=plan,
            error=error,
            report_id=report_id,
            started=started,
            finished=finished,
        )

    def get(self, run_id: str, *, user_id: str | None = None) -> dict[str, Any] | None:
        row = self.db.get_run(run_id)
        if row is None:
            return None
        if user_id is not None and row.get("user_id") != user_id:
            return None
        return row

    def list(
        self,
        owner: str | None = None,
        name: str | None = None,
        limit: int = 100,
        *,
        user_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return self.db.list_runs(owner, name, limit, user_id=user_id)


class ReportStore:
    """Persist and query generated reports."""

    def __init__(self, db: Database | None = None) -> None:
        self.db = db or get_db()

    def save(
        self,
        report: Report,
        *,
        analysis_id: str | None = None,
        markdown_path: str | None = None,
        user_id: str | None = None,
    ) -> None:
        payload = report.model_dump(mode="json")
        self.db.save_report(
            payload,
            analysis_id=analysis_id,
            markdown_path=markdown_path,
            user_id=user_id if user_id is not None else report.user_id,
        )

    def get(self, report_id: str, *, user_id: str | None = None) -> dict[str, Any] | None:
        return self.db.get_report(report_id, user_id=user_id)

    def to_report(self, raw: dict[str, Any]) -> Report:
        """Rehydrate a stored dict into a Report model."""
        return Report.model_validate(raw)

    def list(
        self,
        repository: str | None = None,
        limit: int = 100,
        *,
        user_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return self.db.list_reports(repository, limit, user_id=user_id)
