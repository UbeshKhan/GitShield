"""Collector model (Person 1). Frozen contract source: matrix §1.8.

`port` is the collector's primary port: for `type=vector` this is the Prometheus
exporter port (default 9598); for `synthetic` it is the simulator's configured port.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class Collector(BaseModel):
    id: UUID
    name: str = Field(min_length=1)
    type: Literal['synthetic', 'vector']
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)  # TC-06
    metrics_endpoint: str = Field(min_length=1)
    last_seen: Optional[datetime] = None
