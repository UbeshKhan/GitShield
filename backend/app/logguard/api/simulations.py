"""Simulations router (Person 3): POST /simulations/run.

CP-3: validates the scenario against the frozen `SimulationScenario` model
(matrix §1.9, incl. A20/A21 fields), generates the canonical batch via the
simulator (matrix §3), persists it through ingestion, runs detection, and
returns 202 `{simulation_id, start_time, status: "running"}` (frozen
response shape). Incidents produced are visible via the incidents API.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Body, Depends
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.logguard.api.dependencies import get_db, rate_limit, require_api_key, viewer_owner
from app.logguard.api.dto import SimulationRunDTO
from app.logguard.api.errors import api_error
from app.logguard.config import get_settings
from app.logguard.detection.engine import detect
from app.logguard.detection.thresholds import DetectionThresholds
from app.logguard.ingestion.ingestion import DuplicateBatchError, IngestionService
from app.logguard.ingestion.simulator import generate_batch
from app.logguard.models.telemetry import SimulationScenario
from app.logguard.storage.repository import StorageRepository

router = APIRouter(
    prefix="/simulations",
    tags=["simulations"],
    dependencies=[Depends(rate_limit), Depends(require_api_key)],
)


def _coerce_stage_names(scenario: dict) -> dict:
    """API accepts string stage shorthand; model wants PipelineStage objects (A7)."""
    stages = scenario.get("stages")
    if isinstance(stages, list):
        coerced = []
        for item in stages:
            if isinstance(item, str):
                coerced.append({"name": item})
            else:
                coerced.append(item)
        scenario = {**scenario, "stages": coerced}
    return scenario


@router.post("/run", status_code=202, response_model=SimulationRunDTO)
def run_simulation(
    payload: dict = Body(...),
    db: Session = Depends(get_db),
    owner: str | None = Depends(viewer_owner),
) -> SimulationRunDTO:
    scenario_raw = payload.get("scenario") if isinstance(payload, dict) else None
    if not isinstance(scenario_raw, dict):
        raise api_error(400, "Request body must include a 'scenario' object")
    scenario_raw = _coerce_stage_names(scenario_raw)
    try:
        scenario = SimulationScenario.model_validate(scenario_raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        loc = ".".join(str(p) for p in first["loc"])
        raise api_error(400, f"Invalid scenario ({loc}): {first['msg']}") from exc

    # Generate + persist + detect (CP-3 acceptance: the endpoint actually
    # generates and persists batches, not just validation).
    batch_id = uuid4()
    batch = generate_batch(scenario, batch_id=batch_id)
    service = IngestionService(db)
    try:
        service.ingest_batch(batch)
    except DuplicateBatchError as exc:
        raise api_error(409, str(exc)) from exc

    repo = StorageRepository(db)
    pipeline = repo.ensure_default_pipeline()
    thresholds = DetectionThresholds.from_settings(get_settings())
    result = detect(batch, UUID(pipeline.id), thresholds)
    for incident in result.incidents:
        repo.save_incident(incident, owner_id=owner)

    now = datetime.now(timezone.utc)
    start_time = now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"
    return SimulationRunDTO(simulation_id=str(uuid4()), start_time=start_time, status="running")
