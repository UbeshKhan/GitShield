"""Analysis endpoints: start a run and poll its status."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException

from ...config import Settings, get_settings, normalize_owner_name
from ...llm.base import ProviderUnavailableError
from ...models import AnalysisStatus
from ...schemas import AnalysisStartRequest, RunOut
from ...services import AnalysisService
from ..dependencies import get_analysis_service, require_user

logger = logging.getLogger(__name__)

router = APIRouter()

_WAIT_TIMEOUT_SECONDS = 60


def _run_out_from_db(row: dict) -> RunOut:
    return RunOut(
        id=row["id"],
        owner=row["owner"],
        name=row["name"],
        branch=row.get("branch", "main"),
        status=row.get("status", "pending"),
        plan=row.get("plan"),
        error=row.get("error"),
        report_id=row.get("report_id"),
        started_at=row.get("started_at"),
        finished_at=row.get("finished_at"),
        created_at=row.get("created_at"),
    )


@router.post("/start", response_model=RunOut, status_code=202)
def start(
    payload: AnalysisStartRequest,
    service: AnalysisService = Depends(get_analysis_service),
    settings: Settings = Depends(get_settings),
    user: dict = Depends(require_user),
) -> RunOut:
    """Start an analysis.

    By default the run executes in the background and this endpoint
    returns immediately with the run id. With ``wait=true`` the request
    blocks until the analysis completes (bounded to 60s) — convenient
    for small repositories and for tests.
    """
    # Session validated by require_user; the service carries the user id.
    user_id = user["id"]

    try:
        owner, name = normalize_owner_name(payload.owner, payload.name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    branch = payload.branch or "main"
    if payload.wait:
        # Acquire a concurrency slot so the limit is enforced identically
        # for both the synchronous and background paths.
        run = service.start_analysis(owner, name, branch, user_id=user_id)
        service.runs.update(run.id, AnalysisStatus.RUNNING.value, started=True)
        try:
            with service._concurrency_semaphore:
                out = service.execute(owner, name, payload.branch, user_id=user_id)
            service.runs.update(
                run.id,
                AnalysisStatus.COMPLETED.value,
                report_id=out.report.id,
                finished=True,
            )
        except ProviderUnavailableError as exc:
            logger.warning("analysis %s: provider unavailable: %s", run.id, exc)
            service.runs.update(
                run.id,
                AnalysisStatus.FAILED.value,
                error=str(exc),
                finished=True,
            )
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            logger.exception("analysis %s failed: %s", run.id, exc)
            service.runs.update(
                run.id,
                AnalysisStatus.FAILED.value,
                error=str(exc),
                finished=True,
            )
            # Return a generic message; details are logged server-side only.
            raise HTTPException(
                status_code=500,
                detail="Analysis failed. Check server logs for details.",
            ) from exc
        row = service.runs.get(run.id)
        return _run_out_from_db(row or run.model_dump())

    run = service.start_in_background(owner, name, payload.branch, user_id=user_id)
    return _run_out_from_db(service.runs.get(run.id) or run.model_dump())


@router.get("/{analysis_id}", response_model=RunOut)
def get_analysis(
    analysis_id: str,
    service: AnalysisService = Depends(get_analysis_service),
    user: dict = Depends(require_user),
) -> RunOut:
    """Poll the status of an analysis run owned by the current user."""
    row = service.runs.get(analysis_id)
    if row is None or row.get("user_id") != user["id"]:
        raise HTTPException(status_code=404, detail=f"analysis {analysis_id!r} not found")
    return _run_out_from_db(row)
