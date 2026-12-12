"""Severity mapping (Person 2).

Frozen contract source: LOGGUARD_CONTRACT_TEST_MATRIX.md §2.4 (single MVP
freeze, A6). Pure functions — no I/O.
"""
from __future__ import annotations

from typing import Literal

Priority = Literal["low", "medium", "high", "critical"]

# Evidence types whose priority follows the unexplained-loss rule.
LOSS_TYPES = ("collection_loss", "transmission_loss", "processing_loss", "multi_stage_loss")


def loss_priority(unexplained_pct: float, threshold_applied: str) -> Priority:
    """Unexplained-loss severity (matrix §2.4 row 1).

    critical if unexplained_pct >= 10%; high if > 5% (percentage path);
    medium if triggered only via the low-volume absolute path.
    """
    if threshold_applied == "absolute":
        return "medium"
    if unexplained_pct >= 0.10:
        return "critical"
    if unexplained_pct > 0.05:
        return "high"
    return "medium"


def filtering_priority(filtered_pct: float, filter_threshold_pct: float) -> Priority:
    """Intentional filtering: low base; medium when share exceeds threshold."""
    return "medium" if filtered_pct > filter_threshold_pct else "low"


def dead_letter_priority(dead_letter_pct: float) -> Priority:
    """Dead letter: medium base (dlq > 0); high when share exceeds 10%."""
    return "high" if dead_letter_pct > 0.10 else "medium"


def delay_priority() -> Priority:
    return "medium"


def low_priority() -> Priority:
    """duplicate_inflation / counter_reset / out_of_order are always low."""
    return "low"
