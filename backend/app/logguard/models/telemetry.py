"""Telemetry models (Person 1).

Frozen contract source: LOGGUARD_CONTRACT_TEST_MATRIX.md §1.1, §1.2, §1.9.
- "Min 1 event" on TelemetryBatch is a *recommendation*, not a hard constraint.
- No `pending` event status exists (matrix A4); pending is batch metadata.
- SimulationScenario carries the optional A20/A21 simulator-control fields:
  dead_letter_rate (0.0-1.0, default None) and counter_reset (default False).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.logguard.models.pipeline import PipelineStage


class TelemetryEvent(BaseModel):
    event_id: UUID
    stage: str = Field(min_length=1)
    timestamp: datetime  # ISO 8601 UTC, millisecond precision (matrix A1)
    payload: Dict[str, Any]  # may be {}
    status: Literal['received', 'processed', 'failed', 'filtered', 'dead_letter']
    error: Optional[str] = None


class TelemetryBatch(BaseModel):
    batch_id: UUID
    ingestion_time: datetime
    events: "List[TelemetryEvent]"  # recommendation: min 1 — NOT enforced
    source: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    metadata: Optional[Dict[str, Any]] = None


class SimulationScenario(BaseModel):
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    stages: "List[PipelineStage]"  # recommendation: min 2 — NOT enforced
    loss_patterns: Dict[str, Any]  # required; keys/values validated below
    intentional_filter: Optional[bool] = False
    delay: Optional[int] = Field(default=None, ge=0)  # ms; TC-09
    duplicate_rate: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    out_of_order: Optional[bool] = False
    dead_letter_rate: Optional[float] = Field(default=None, ge=0.0, le=1.0)  # A20
    counter_reset: Optional[bool] = False  # A21

    @model_validator(mode="after")
    def _validate_loss_patterns(self) -> "SimulationScenario":
        stage_names = {s.name for s in self.stages}
        for key, value in self.loss_patterns.items():
            if key not in stage_names:
                raise ValueError(
                    f"loss_patterns key {key!r} is not one of the scenario stages: "
                    f"{sorted(stage_names)}"
                )
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(
                    f"loss_patterns value for {key!r} must be a number in [0.0, 1.0]"
                )
            if not (0.0 <= float(value) <= 1.0):
                raise ValueError(
                    f"loss_patterns value for {key!r} must be within [0.0, 1.0]"
                )
        return self
