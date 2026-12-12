"""Incident + root-cause explanation models (Person 2).

Frozen contract source: LOGGUARD_CONTRACT_TEST_MATRIX.md §1.5, §1.7.
"""
from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.logguard.models.detection import DetectionEvidence


class RootCauseExplanation(BaseModel):
    id: UUID
    incident_id: UUID
    title: str = Field(min_length=1)
    body: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)  # inclusive bounds (matrix §1.7)
    evidence_ids: List[UUID] = Field(min_length=1)
    created_at: datetime


class Incident(BaseModel):
    id: UUID
    pipeline_id: UUID
    batch_id: UUID
    detected_at: datetime
    status: Literal['open', 'closed', 'in_progress']
    # Hard requirement: an Incident is only created with >= 1 evidence item (matrix §1.5).
    evidence: List[DetectionEvidence] = Field(min_length=1)
    explanation: Optional[RootCauseExplanation] = None
    priority: Literal['low', 'medium', 'high', 'critical']
    created_by: Optional[str] = None
