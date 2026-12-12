"""Health router (Person 3): GET /api/v1/health -> 200 (kickoff Hour 0-1 gate)."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.logguard.api.dependencies import rate_limit
from app.logguard.api.dto import HealthDTO

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthDTO, dependencies=[Depends(rate_limit)])
def health() -> HealthDTO:
    return HealthDTO(status="ok")
