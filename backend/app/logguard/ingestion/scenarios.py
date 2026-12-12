"""Canonical simulator scenarios (Person 1).

Frozen contract source: LOGGUARD_CONTRACT_TEST_MATRIX.md §3 (Normal baseline
+ S1–S10), §3.11 (LV-1/LV-2), §3.12 (P-1). Each scenario is the complete
`SimulationScenario` input from the matrix, plus the expected stage counts
the simulator must reproduce exactly.
"""
from __future__ import annotations

from app.logguard.models.pipeline import PipelineStage
from app.logguard.models.telemetry import SimulationScenario

BASE_TIME = "2026-12-11T18:00:00.000Z"
STAGE_NAMES = ["collector", "transmitter", "processor", "storage"]


def _stages() -> list[PipelineStage]:
    return [PipelineStage(name=name) for name in STAGE_NAMES]


def _scenario(name: str, description: str, **kwargs) -> SimulationScenario:
    return SimulationScenario(
        name=name,
        description=description,
        stages=_stages(),
        **kwargs,
    )


# name -> (scenario, expected stage_counts)
SCENARIOS: dict[str, tuple[SimulationScenario, dict[str, int]]] = {
    "normal_baseline": (
        _scenario(
            "normal_baseline",
            "No loss, no filtering, no delay at any stage",
            loss_patterns={},
        ),
        {
            "generated": 1000, "collected": 1000, "transmitted": 1000,
            "processed": 1000, "stored": 1000, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "collector_loss": (  # S1
        _scenario(
            "collector_loss",
            "10% events lost at collector",
            loss_patterns={"collector": 0.10},
        ),
        {
            "generated": 1000, "collected": 900, "transmitted": 900,
            "processed": 900, "stored": 900, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "intentional_filtering": (  # S2 (A19 convention)
        _scenario(
            "intentional_filtering",
            "15% of events intentionally filtered at processor",
            loss_patterns={"processor": 0.15},
            intentional_filter=True,
        ),
        {
            "generated": 1000, "collected": 1000, "transmitted": 1000,
            "processed": 850, "stored": 850, "filtered": 150,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "processing_delay": (  # S3
        _scenario(
            "processing_delay",
            "300ms processing latency between processor and storage",
            loss_patterns={},
            delay=300,
        ),
        {
            "generated": 1000, "collected": 1000, "transmitted": 1000,
            "processed": 1000, "stored": 1000, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "dead_letter_queue": (  # S4 (A20)
        _scenario(
            "dead_letter_queue",
            "5% of events routed to dead-letter queue at processor",
            loss_patterns={},
            dead_letter_rate=0.05,
        ),
        {
            "generated": 1000, "collected": 1000, "transmitted": 1000,
            "processed": 1000, "stored": 950, "filtered": 0,
            "dead_letter": 50, "pending": 0,
        },
    ),
    "duplicate_inflation": (  # S5
        _scenario(
            "duplicate_inflation",
            "7% duplicate events introduced at transmitter",
            loss_patterns={},
            duplicate_rate=0.07,
        ),
        {
            "generated": 1000, "collected": 1000, "transmitted": 1070,
            "processed": 1070, "stored": 1070, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "counter_reset": (  # S6 (A21)
        _scenario(
            "counter_reset",
            "Collector counter resets from 1000 to 0 mid-batch",
            loss_patterns={},
            counter_reset=True,
        ),
        {
            "generated": 1000, "collected": 1000, "transmitted": 1000,
            "processed": 1000, "stored": 1000, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "out_of_order": (  # S7
        _scenario(
            "out_of_order",
            "Event timestamps arrive non-monotonically at processor",
            loss_patterns={},
            out_of_order=True,
        ),
        {
            "generated": 1000, "collected": 1000, "transmitted": 1000,
            "processed": 1000, "stored": 1000, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "multi_stage_loss": (  # S8
        _scenario(
            "multi_stage_loss",
            "10% loss at collector and 10% of remaining lost at transmitter",
            loss_patterns={"collector": 0.10, "transmitter": 0.10},
        ),
        {
            "generated": 1000, "collected": 900, "transmitted": 810,
            "processed": 810, "stored": 810, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "processing_loss": (  # S9 (A5: 6% fixture)
        _scenario(
            "processing_loss",
            "6% events lost at processor (adjusted from spec's 5% boundary case)",
            loss_patterns={"processor": 0.06},
        ),
        {
            "generated": 1000, "collected": 1000, "transmitted": 1000,
            "processed": 940, "stored": 940, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "transmission_loss": (  # S10 (A5: 6% fixture)
        _scenario(
            "transmission_loss",
            "6% events lost at transmitter (adjusted from spec's 5% boundary case)",
            loss_patterns={"transmitter": 0.06},
        ),
        {
            "generated": 1000, "collected": 1000, "transmitted": 940,
            "processed": 940, "stored": 940, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    # Boundary companions (matrix §3.11/§3.12) — detection tests, not demo scenarios.
    "low_volume_loss": (  # LV-1
        _scenario(
            "low_volume_loss",
            "6 of 50 events lost at collector (low-volume absolute path)",
            loss_patterns={"collector": 0.12},
        ),
        {
            "generated": 50, "collected": 44, "transmitted": 44,
            "processed": 44, "stored": 44, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "low_volume_silent": (  # LV-2
        _scenario(
            "low_volume_silent",
            "5 of 50 events lost at collector (within absolute limit)",
            loss_patterns={"collector": 0.10},
        ),
        {
            "generated": 50, "collected": 45, "transmitted": 45,
            "processed": 45, "stored": 45, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "processing_loss_boundary": (  # S9 boundary variant: exactly 50/1000, silent
        _scenario(
            "processing_loss_boundary",
            "5% events lost at processor (strict-greater-than boundary)",
            loss_patterns={"processor": 0.05},
        ),
        {
            "generated": 1000, "collected": 1000, "transmitted": 1000,
            "processed": 950, "stored": 950, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "transmission_loss_boundary": (  # S10 boundary variant
        _scenario(
            "transmission_loss_boundary",
            "5% events lost at transmitter (strict-greater-than boundary)",
            loss_patterns={"transmitter": 0.05},
        ),
        {
            "generated": 1000, "collected": 1000, "transmitted": 950,
            "processed": 950, "stored": 950, "filtered": 0,
            "dead_letter": 0, "pending": 0,
        },
    ),
    "pending_inflight": (  # P-1 (§3.12)
        _scenario(
            "pending_inflight",
            "300 events still in flight at storage (pending, not lost)",
            loss_patterns={},
        ),
        {
            "generated": 1000, "collected": 1000, "transmitted": 1000,
            "processed": 1000, "stored": 700, "filtered": 0,
            "dead_letter": 0, "pending": 300,
        },
    ),
}
