"""Detection evidence model (Person 2).

Frozen contract source: LOGGUARD_CONTRACT_TEST_MATRIX.md §1.6.
The `type` Literal is the 10-value evidence taxonomy; `metrics` is an
unstructured Dict[str, Any] (per-type required keys are asserted in tests, not
enforced here, per matrix decision A15).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Literal
from uuid import UUID

from pydantic import BaseModel, Field

EvidenceType = Literal[
    'collection_loss',
    'transmission_loss',
    'processing_loss',
    'intentional_filtering',
    'processing_delay',
    'dead_letter',
    'duplicate_inflation',
    'counter_reset',
    'out_of_order',
    'multi_stage_loss',
]


class DetectionEvidence(BaseModel):
    id: UUID
    incident_id: UUID
    type: EvidenceType
    description: str = Field(min_length=1)
    metrics: Dict[str, Any]
    timestamp: datetime
