"""Data classes carried by every stored record (Section 4.2)."""

from __future__ import annotations

from enum import Enum


class DataClass(str, Enum):
    MEASURED_PILOT = "measured_pilot"
    DOCUMENTED_PARAMETER = "documented_parameter"
    LITERATURE_PARAMETER = "literature_parameter"
    SIMULATED = "simulated"
    SYNTHETIC_ATTACK = "synthetic_attack"
    TEST_ONLY = "test_only"
    DEMO = "demo"


# Classes excluded from analytics unless the user explicitly opens them.
EXCLUDED_FROM_ANALYTICS = frozenset({DataClass.TEST_ONLY.value, DataClass.DEMO.value})

# Source types of the assumption register (Section 4.1).
SOURCE_TYPES = ("measured_pilot", "documented_parameter", "literature_parameter", "derived", "assumption")


def run_data_class(mode: str) -> str:
    """Data class of the records produced by a run in the given operating mode."""
    if mode == "test":
        return DataClass.TEST_ONLY.value
    if mode == "demo":
        return DataClass.DEMO.value
    return DataClass.SIMULATED.value
