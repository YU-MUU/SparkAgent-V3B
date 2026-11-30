"""V3B: an index-only recognition architecture with byte-exact matching."""

from .v3b import (
    ZONES, ZONE_SPECS, ZoneSpec,
    Raw, Ard, Index,
    Rec, Claim, Judgment,
    Method, MethodBook, reward, REWARD,
    Record, RecordEntry,
    Whole, SensorRing, ActuatorRing, Scheduler,
    run_cycle, runtime_demo,
)
from .field import encode_frame, cell_name, pixel_name, whole_name

__all__ = [
    "ZONES", "ZONE_SPECS", "ZoneSpec",
    "Raw", "Ard", "Index",
    "Rec", "Claim", "Judgment",
    "Method", "MethodBook", "reward", "REWARD",
    "Record", "RecordEntry",
    "Whole", "SensorRing", "ActuatorRing", "Scheduler",
    "run_cycle", "runtime_demo",
    "encode_frame", "cell_name", "pixel_name", "whole_name",
]
