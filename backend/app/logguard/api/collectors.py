"""Collectors router (Person 3): GET /collectors.

Empty list -> 200 `[]`, never 404 (matrix §4.3 item 10). `api_endpoint`
(:8686 observability API, disabled by default) is DTO-only (matrix A9);
`metrics_endpoint` points at the Prometheus exporter (:9598).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logguard.api.dependencies import get_db, rate_limit
from app.logguard.api.dto import CollectorDTO, collector_to_dto
from app.logguard.storage.models import CollectorRow

router = APIRouter(prefix="/collectors", tags=["collectors"], dependencies=[Depends(rate_limit)])


@router.get("", response_model=list[CollectorDTO])
def list_collectors(db: Session = Depends(get_db)) -> list[CollectorDTO]:
    rows = db.scalars(select(CollectorRow).order_by(CollectorRow.name)).all()
    return [collector_to_dto(row) for row in rows]
