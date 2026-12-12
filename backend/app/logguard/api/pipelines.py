"""Pipelines router (Person 3).

- GET /pipelines: list with `stages` projected to strings (matrix A8).
- GET /pipelines/{id}: 200 / 404 unknown / 400 malformed UUID.
- GET /pipelines/{id}/health: A23 — registered pipeline with no batches
  returns 200 `status: "unknown"`, `last_batch_time: null`, zeroed metrics.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.logguard.api.dependencies import get_db, rate_limit
from app.logguard.api.dto import PipelineDTO, PipelineHealthDTO, pipeline_health, pipeline_to_dto
from app.logguard.api.errors import api_error
from app.logguard.storage.repository import StorageRepository

router = APIRouter(prefix="/pipelines", tags=["pipelines"], dependencies=[Depends(rate_limit)])


def _parse_pipeline_id(raw: str) -> UUID:
    try:
        return UUID(raw)
    except (ValueError, AttributeError) as exc:
        raise api_error(400, "Invalid pipeline id: must be a UUID") from exc


@router.get("", response_model=list[PipelineDTO])
def list_pipelines(db: Session = Depends(get_db)) -> list[PipelineDTO]:
    repo = StorageRepository(db)
    repo.ensure_default_pipeline()
    return [pipeline_to_dto(row) for row in repo.list_pipelines()]


@router.get("/{pipeline_id}", response_model=PipelineDTO)
def get_pipeline(pipeline_id: str, db: Session = Depends(get_db)) -> PipelineDTO:
    parsed = _parse_pipeline_id(pipeline_id)
    repo = StorageRepository(db)
    repo.ensure_default_pipeline()
    row = repo.get_pipeline(parsed)
    if row is None:
        raise api_error(404, f"Pipeline {parsed} not found")
    return pipeline_to_dto(row)


@router.get("/{pipeline_id}/health", response_model=PipelineHealthDTO)
def get_pipeline_health(pipeline_id: str, db: Session = Depends(get_db)) -> PipelineHealthDTO:
    parsed = _parse_pipeline_id(pipeline_id)
    repo = StorageRepository(db)
    repo.ensure_default_pipeline()
    row = repo.get_pipeline(parsed)
    if row is None:
        raise api_error(404, f"Pipeline {parsed} not found")
    latest = repo.latest_batch()
    counts = repo.count_events_by_stage(UUID(latest.id)) if latest is not None else {}
    return pipeline_health(row, latest, counts)
