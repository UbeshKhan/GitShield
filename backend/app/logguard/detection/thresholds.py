"""Configurable detection thresholds (Person 2, plumbing only).

Defaults are the frozen matrix §2.1 values. Full algorithm semantics
(strict-`>` comparisons, unexplained-loss formula, severity table) land at
CP-4 with the detection engine.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.logguard.config import Settings


@dataclass(frozen=True)
class DetectionThresholds:
    loss_threshold_pct: float = 0.05
    min_volume_threshold: int = 100
    absolute_loss_limit: int = 5
    filter_threshold_pct: float = 0.10
    delay_threshold_ms: int = 200
    dup_threshold_pct: float = 0.05

    @classmethod
    def from_settings(cls, settings: Settings) -> "DetectionThresholds":
        return cls(
            loss_threshold_pct=settings.loss_threshold_pct,
            min_volume_threshold=settings.min_volume_threshold,
            absolute_loss_limit=settings.absolute_loss_limit,
            filter_threshold_pct=settings.filter_threshold_pct,
            delay_threshold_ms=settings.delay_threshold_ms,
            dup_threshold_pct=settings.dup_threshold_pct,
        )
