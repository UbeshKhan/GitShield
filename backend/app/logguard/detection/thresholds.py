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
    # CP-14 disappearance-detection thresholds (additive; new env vars).
    silence_threshold_minutes: float = 15.0
    recent_window_minutes: float = 10.0
    baseline_window_minutes: float = 60.0
    volume_drop_threshold_pct: float = 0.5
    min_baseline_events: int = 20
    intermittent_min_gaps: int = 3
    intermittent_min_gap_minutes: float = 2.0

    @classmethod
    def from_settings(cls, settings: Settings) -> "DetectionThresholds":
        return cls(
            loss_threshold_pct=settings.loss_threshold_pct,
            min_volume_threshold=settings.min_volume_threshold,
            absolute_loss_limit=settings.absolute_loss_limit,
            filter_threshold_pct=settings.filter_threshold_pct,
            delay_threshold_ms=settings.delay_threshold_ms,
            dup_threshold_pct=settings.dup_threshold_pct,
            silence_threshold_minutes=settings.silence_threshold_minutes,
            recent_window_minutes=settings.recent_window_minutes,
            baseline_window_minutes=settings.baseline_window_minutes,
            volume_drop_threshold_pct=settings.volume_drop_threshold_pct,
            min_baseline_events=settings.min_baseline_events,
            intermittent_min_gaps=settings.intermittent_min_gaps,
            intermittent_min_gap_minutes=settings.intermittent_min_gap_minutes,
        )
