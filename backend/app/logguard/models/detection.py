"""Detection evidence model (Person 2).

Frozen contract source: LOGGUARD_CONTRACT_TEST_MATRIX.md §1.6.
The `type` Literal is the 10-value evidence taxonomy; `metrics` is an
unstructured Dict[str, Any] (per-type required keys are asserted in tests, not
enforced here, per matrix decision A15).

CP-14 additive extension: the 10-value taxonomy is *extended* (never
mutated) with four source-level disappearance types. The frozen contract
could not express between-batch source silence, volume drops, intermittent
delivery, or recovery; no existing type, endpoint shape, or DTO field
changes. The DB column is plain String (no migration required).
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
    # CP-14 additions (source-level disappearance detection).
    'source_silence',
    'volume_drop',
    'intermittent_delivery',
    'source_recovery',
]


class DetectionEvidence(BaseModel):
    id: UUID
    incident_id: UUID
    type: EvidenceType
    description: str = Field(min_length=1)
    metrics: Dict[str, Any]
    timestamp: datetime
