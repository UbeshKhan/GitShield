"""API package (Person 3): routers + DTOs + auth/rate-limit dependencies.

All 10 documented endpoints live under `/api/v1` (LOGGUARD_API_CONTRACTS.md).
"""
from app.logguard.api import (
    collectors,
    dashboard,
    health,
    incidents,
    pipelines,
    simulations,
    telemetry,
)

__all__ = [
    "collectors",
    "dashboard",
    "health",
    "incidents",
    "pipelines",
    "simulations",
    "telemetry",
]
