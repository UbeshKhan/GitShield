"""Pipeline domain models (Person 2).

Frozen contract source: LOGGUARD_CONTRACT_TEST_MATRIX.md §1.3, §1.4.
Do not add/remove/rename fields or change types/defaults/Literals/constraints.
"Min 2 stages" is a matrix *recommendation*, not a hard constraint -> no min_length.
"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class PipelineStage(BaseModel):
    name: str = Field(min_length=1)
    description: Optional[str] = None


class Pipeline(BaseModel):
    id: UUID
    name: str = Field(min_length=1)
    stages: List[PipelineStage]  # recommendation: min 2 — NOT enforced
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _check_stage_names_and_timestamps(self) -> "Pipeline":
        names = [s.name for s in self.stages]
        if len(names) != len(set(names)):
            raise ValueError("Pipeline.stages names must be unique")
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must be >= created_at")
        return self
