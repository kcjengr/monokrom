"""Unit-aware default generation settings for DXF work."""
from __future__ import annotations

from .model import GenerationSettings, LeadSettings

DEFAULT_FLATTEN_MM = 0.05
DEFAULT_CHAIN_MM = 0.01
DEFAULT_LEADIN_MM = 4.0
DEFAULT_TAB_MM = 5.0


def machine_unit_mm(metric: bool) -> float:
    return 1.0 if metric else 25.4


def default_generation_settings(metric: bool) -> GenerationSettings:
    unit = machine_unit_mm(metric)
    lead = DEFAULT_LEADIN_MM / unit
    return GenerationSettings(
        chaining_tolerance=DEFAULT_CHAIN_MM / unit,
        flatten_tolerance=DEFAULT_FLATTEN_MM / unit,
        collision_flatten_tolerance=DEFAULT_FLATTEN_MM / unit,
        lead_settings=LeadSettings(
            lead_in_enabled=True,
            lead_in_length=lead,
            lead_in_radius=lead,
            lead_out_enabled=False,
            lead_out_length=lead,
            lead_out_radius=lead,
        ),
        tab_width=DEFAULT_TAB_MM / unit,
    )
