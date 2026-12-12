"""Configurable thresholds for pipeline discrepancy detection (CP-15).

Defaults mirror the frozen detection thresholds (`LOGGUARD_DETECTION_SPEC.md`
§1) so the two features never disagree about what "a significant loss" means,
and add the windowed-analysis knobs that only this feature needs.

Every value is a plain dataclass field so callers can pass their own instance
(no environment coupling). `from_settings()` maps the shared settings.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.logguard.config import Settings


@dataclass(frozen=True)
class DiscrepancyThresholds:
    # -- magnitude (shared with the frozen detection defaults) ------------
    loss_threshold_pct: float = 0.05
    min_volume_threshold: int = 100
    absolute_missing_limit: int = 5
    duplicate_tolerance_pct: float = 0.05

    # -- windowed comparison ----------------------------------------------
    window_seconds: int = 60
    late_arrival_grace_seconds: int = 120
    max_window_gap_windows: int = 2

    # -- sudden divergence -------------------------------------------------
    # A window-to-window increase of the discrepancy share that counts as a
    # sudden divergence even when both windows were already lossy.
    sudden_jump_pct: float = 0.05

    # -- persistence / confirmation ---------------------------------------
    # Consecutive lossy windows needed to call a discrepancy persistent.
    persist_windows: int = 3
    # Low-volume (absolute-path) discrepancies are only confirmed after this
    # many consecutive windows; a single window stays "suspected".
    low_volume_confirm_windows: int = 2

    # -- recovery ----------------------------------------------------------
    recovery_tolerance_pct: float = 0.02
    recovery_windows: int = 2

    def __post_init__(self) -> None:
        if not 0.0 <= self.loss_threshold_pct <= 1.0:
            raise ValueError("loss_threshold_pct must be within [0.0, 1.0]")
        if not 0.0 <= self.duplicate_tolerance_pct <= 1.0:
            raise ValueError("duplicate_tolerance_pct must be within [0.0, 1.0]")
        if not 0.0 <= self.sudden_jump_pct <= 1.0:
            raise ValueError("sudden_jump_pct must be within [0.0, 1.0]")
        if not 0.0 <= self.recovery_tolerance_pct <= 1.0:
            raise ValueError("recovery_tolerance_pct must be within [0.0, 1.0]")
        if self.window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        if self.min_volume_threshold < 0 or self.absolute_missing_limit < 0:
            raise ValueError("volume limits must be non-negative")
        if self.persist_windows < 1 or self.recovery_windows < 1:
            raise ValueError("persist_windows and recovery_windows must be >= 1")
        if self.low_volume_confirm_windows < 1:
            raise ValueError("low_volume_confirm_windows must be >= 1")
        if self.max_window_gap_windows < 0:
            raise ValueError("max_window_gap_windows must be non-negative")

    @classmethod
    def from_settings(cls, settings: Settings) -> DiscrepancyThresholds:
        """Reuse the shared LogGuard settings; windowed knobs keep defaults."""
        return cls(
            loss_threshold_pct=settings.loss_threshold_pct,
            min_volume_threshold=settings.min_volume_threshold,
            absolute_missing_limit=settings.absolute_loss_limit,
        )
