"""Telemetry router (Person 3): POST /telemetry/batches.

Frozen behavior (matrix §4.2 row 1, A11/A12/A13/A14):
- Auth: X-API-KEY required (401 missing / 403 invalid).
- 201 with `{batch_id, ingestion_time, source, source_id, count}`.
- 409 on duplicate `batch_id`.
- 400 on schema/enum/UUID errors (e.g. status "pending" — matrix A4).
- Optional client `count` must match `len(events)` when sent (A12).
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy.orm import Session

from app.logguard.api.dependencies import get_db, rate_limit, require_api_key
from app.logguard.api.dto import BatchAcceptedDTO, iso_ms
from app.logguard.api.errors import api_error
from app.logguard.config import get_settings
from app.logguard.detection.engine import detect
from app.logguard.detection.thresholds import DetectionThresholds
from app.logguard.ingestion.ingestion import DuplicateBatchError, IngestionService
from app.logguard.ingestion.normalizer import NormalizationError, normalize_batch
from app.logguard.storage.repository import StorageRepository

router = APIRouter(
    prefix="/telemetry",
    tags=["telemetry"],
    dependencies=[Depends(rate_limit), Depends(require_api_key)],
)


@router.post("/batches", status_code=201, response_model=BatchAcceptedDTO)
def ingest_batch(
    request: Request,
    payload: dict = Body(...),
    db: Session = Depends(get_db),
) -> BatchAcceptedDTO:
    # A12: optional client-declared count must match len(events) when sent.
    declared = payload.get("count")
    events = payload.get("events")
    if declared is not None and isinstance(events, list) and declared != len(events):
        raise api_error(400, "events count does not match declared count")

    try:
        batch = normalize_batch(payload)
    except NormalizationError as exc:
        raise api_error(400, str(exc)) from exc

    service = IngestionService(db)
    try:
        count = service.ingest_batch(batch)
    except DuplicateBatchError as exc:
        raise api_error(409, str(exc)) from exc

    # Detection runs on the persisted batch (Phase 3 / CP-3 acceptance:
    # incidents are generated from persisted telemetry).
    repo = StorageRepository(db)
    pipeline = repo.ensure_default_pipeline()
    thresholds = DetectionThresholds.from_settings(get_settings())
    result = detect(batch, UUID(pipeline.id), thresholds)
    for incident in result.incidents:
        repo.save_incident(incident)

    # CP-14: run source disappearance and pipeline discrepancy detection across batches.
    try:
        from app.logguard.detection.disappearance import evaluate_source_disappearance
        evaluate_source_disappearance(db, batch, UUID(pipeline.id), thresholds)
    except Exception:
        import logging
        logging.getLogger(__name__).warning("Source disappearance evaluation failed", exc_info=True)

    return BatchAcceptedDTO(
        batch_id=str(batch.batch_id),
        ingestion_time=iso_ms(batch.ingestion_time) or "",
        source=batch.source,
        source_id=batch.source_id,
        count=count,
    )
