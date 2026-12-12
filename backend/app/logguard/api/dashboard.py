"""Dashboard router (Person 3): GET /dashboard/summary."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.logguard.api.dependencies import get_db, rate_limit
from app.logguard.api.dto import DashboardSummaryDTO
from app.logguard.storage.models import IncidentRow

router = APIRouter(prefix="/dashboard", tags=["dashboard"], dependencies=[Depends(rate_limit)])


@router.get("/summary", response_model=DashboardSummaryDTO)
def dashboard_summary(db: Session = Depends(get_db)) -> DashboardSummaryDTO:
    total = db.scalar(select(func.count()).select_from(IncidentRow)) or 0
    open_count = (
        db.scalar(
            select(func.count()).select_from(IncidentRow).where(IncidentRow.status == "open")
        )
        or 0
    )
    high = (
        db.scalar(
            select(func.count())
            .select_from(IncidentRow)
            .where(IncidentRow.priority.in_(["high", "critical"]))
        )
        or 0
    )
    now = datetime.now(timezone.utc)
    last_update = now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"
    return DashboardSummaryDTO(
        total_incidents=int(total),
        open_incidents=int(open_count),
        high_priority=int(high),
        last_update=last_update,
    )
