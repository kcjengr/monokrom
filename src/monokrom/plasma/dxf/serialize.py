"""Serialization helpers for DXF sidecar and global presets."""
from __future__ import annotations

from typing import Optional

from .model import (
    ContourOverride,
    CutStyle,
    CutStyleOverride,
    LayerDefaults,
    LeadOverride,
    LeadSettings,
    LeadType,
    Operation,
    PerforatePlacement,
    PerforateSettings,
    Placement,
    PlacementMode,
)


def enum_value(value) -> Optional[str]:
    if value is None:
        return None
    return value.value if hasattr(value, "value") else str(value)


def parse_operation(value) -> Optional[Operation]:
    if value is None:
        return None
    try:
        return Operation(str(value))
    except ValueError:
        return None


def parse_lead_type(value) -> Optional[LeadType]:
    if value is None:
        return None
    try:
        return LeadType(str(value))
    except ValueError:
        return None


def lead_settings_to_dict(settings: LeadSettings) -> dict:
    return {
        "lead_in_enabled": settings.lead_in_enabled,
        "lead_in_type": enum_value(settings.lead_in_type),
        "lead_in_length": settings.lead_in_length,
        "lead_in_radius": settings.lead_in_radius,
        "lead_in_angle": settings.lead_in_angle,
        "lead_in_sweep": settings.lead_in_sweep,
        "lead_out_enabled": settings.lead_out_enabled,
        "lead_out_type": enum_value(settings.lead_out_type),
        "lead_out_length": settings.lead_out_length,
        "lead_out_radius": settings.lead_out_radius,
        "lead_out_sweep": settings.lead_out_sweep,
        "overburn_length": settings.overburn_length,
    }


def lead_settings_from_dict(data: dict) -> LeadSettings:
    if not isinstance(data, dict):
        return LeadSettings()
    defaults = LeadSettings()
    lead_in_type = parse_lead_type(data.get("lead_in_type")) or defaults.lead_in_type
    lead_out_type = parse_lead_type(data.get("lead_out_type")) or defaults.lead_out_type
    return LeadSettings(
        lead_in_enabled=bool(data.get("lead_in_enabled", defaults.lead_in_enabled)),
        lead_in_type=lead_in_type,
        lead_in_length=_float(data.get("lead_in_length"), defaults.lead_in_length),
        lead_in_radius=_float(data.get("lead_in_radius"), defaults.lead_in_radius),
        lead_in_angle=_float(data.get("lead_in_angle"), defaults.lead_in_angle),
        lead_in_sweep=_float(data.get("lead_in_sweep"), defaults.lead_in_sweep),
        lead_out_enabled=bool(data.get("lead_out_enabled", defaults.lead_out_enabled)),
        lead_out_type=lead_out_type,
        lead_out_length=_float(data.get("lead_out_length"), defaults.lead_out_length),
        lead_out_radius=_float(data.get("lead_out_radius"), defaults.lead_out_radius),
        lead_out_sweep=_float(data.get("lead_out_sweep"), defaults.lead_out_sweep),
        overburn_length=_float(data.get("overburn_length"), defaults.overburn_length),
    )


def lead_override_to_dict(override: Optional[LeadOverride]) -> Optional[dict]:
    if override is None or override.is_empty():
        return None
    return {
        "enabled": override.enabled,
        "type": enum_value(override.type),
        "length": override.length,
        "radius": override.radius,
        "angle": override.angle,
        "sweep": override.sweep,
    }


def lead_override_from_dict(data) -> Optional[LeadOverride]:
    if not isinstance(data, dict):
        return None
    override = LeadOverride(
        enabled=_bool_or_none(data.get("enabled")),
        type=parse_lead_type(data.get("type")),
        length=_float_or_none(data.get("length")),
        radius=_float_or_none(data.get("radius")),
        angle=_float_or_none(data.get("angle")),
        sweep=_float_or_none(data.get("sweep")),
    )
    return None if override.is_empty() else override


def override_to_dict(override: ContourOverride) -> dict:
    result: dict = {}
    if override.operation is not None:
        result["operation"] = enum_value(override.operation)
    if override.role is not None:
        result["role"] = enum_value(override.role)
    if override.reversed:
        result["reversed"] = True
    if override.ignored:
        result["ignored"] = True
    if override.anchor_fraction is not None:
        result["anchor_fraction"] = override.anchor_fraction
    lead_in = lead_override_to_dict(override.lead_in)
    if lead_in is not None:
        result["lead_in"] = lead_in
    lead_out = lead_override_to_dict(override.lead_out)
    if lead_out is not None:
        result["lead_out"] = lead_out
    cut_style = cut_style_to_dict(override.cut_style)
    if cut_style is not None:
        result["cut_style"] = cut_style
    if override.tabs:
        result["tabs"] = [float(fraction) for fraction in override.tabs]
    if override.tab_leads:
        result["tab_leads"] = True
    return result


def override_from_dict(data) -> Optional[ContourOverride]:
    if not isinstance(data, dict):
        return None
    from .model import Role

    role = None
    raw_role = data.get("role")
    if raw_role is not None:
        try:
            role = Role(str(raw_role))
        except ValueError:
            role = None
    raw_tabs = data.get("tabs", [])
    tabs: list[float] = []
    if isinstance(raw_tabs, list):
        for value in raw_tabs:
            fraction = _float_or_none(value)
            if fraction is not None and fraction == fraction:
                tabs.append(fraction % 1.0)
    tabs.sort()
    override = ContourOverride(
        operation=parse_operation(data.get("operation")),
        role=role,
        reversed=bool(data.get("reversed", False)),
        ignored=bool(data.get("ignored", False)),
        anchor_fraction=_float_or_none(data.get("anchor_fraction")),
        lead_in=lead_override_from_dict(data.get("lead_in")),
        lead_out=lead_override_from_dict(data.get("lead_out")),
        cut_style=cut_style_from_dict(data.get("cut_style")),
        tabs=tabs,
        tab_leads=bool(data.get("tab_leads", False)),
    )
    return None if override.is_empty() else override


def cut_style_to_dict(cut_style: Optional[CutStyleOverride]) -> Optional[dict]:
    if cut_style is None or cut_style.is_empty():
        return None
    return {
        "style": cut_style.style.value,
        "perforate": {
            "cut_size": cut_style.perforate.cut_size,
            "cut_count": int(cut_style.perforate.cut_count),
            "placement": cut_style.perforate.placement.value,
        },
    }


def cut_style_from_dict(data) -> Optional[CutStyleOverride]:
    if not isinstance(data, dict):
        return None
    raw_style = data.get("style", CutStyle.NORMAL.value)
    try:
        style = CutStyle(str(raw_style))
    except ValueError:
        style = CutStyle.NORMAL
    raw_perf = data.get("perforate", {})
    if not isinstance(raw_perf, dict):
        raw_perf = {}
    raw_placement = raw_perf.get("placement", PerforatePlacement.CENTER.value)
    try:
        placement = PerforatePlacement(str(raw_placement))
    except ValueError:
        placement = PerforatePlacement.CENTER
    perforate = PerforateSettings(
        cut_size=_float(raw_perf.get("cut_size"), 20.0),
        cut_count=max(0, int(_float(raw_perf.get("cut_count"), 0.0))),
        placement=placement,
    )
    override = CutStyleOverride(style=style, perforate=perforate)
    return None if override.is_empty() else override


def layer_defaults_to_dict(defaults: Optional[LayerDefaults]) -> Optional[dict]:
    if defaults is None or defaults.is_empty():
        return None
    result: dict = {}
    lead_in = lead_override_to_dict(defaults.lead_in)
    if lead_in is not None:
        result["lead_in"] = lead_in
    lead_out = lead_override_to_dict(defaults.lead_out)
    if lead_out is not None:
        result["lead_out"] = lead_out
    cut_style = cut_style_to_dict(defaults.cut_style)
    if cut_style is not None:
        result["cut_style"] = cut_style
    return result


def layer_defaults_from_dict(data) -> Optional[LayerDefaults]:
    if not isinstance(data, dict):
        return None
    defaults = LayerDefaults(
        lead_in=lead_override_from_dict(data.get("lead_in")),
        lead_out=lead_override_from_dict(data.get("lead_out")),
        cut_style=cut_style_from_dict(data.get("cut_style")),
    )
    return None if defaults.is_empty() else defaults


def placement_to_dict(placement: Placement) -> dict:
    return {
        "mode": placement.mode.value,
        "offset_x": placement.offset_x,
        "offset_y": placement.offset_y,
    }


def placement_from_dict(data) -> tuple[Placement, list[str]]:
    if not isinstance(data, dict):
        return Placement(), []
    warnings: list[str] = []
    raw_mode = data.get("mode", PlacementMode.DXF_ORIGIN.value)
    try:
        mode = PlacementMode(str(raw_mode))
    except ValueError:
        warnings.append(
            f"Unknown placement mode '{raw_mode}'; using DXF origin"
        )
        mode = PlacementMode.DXF_ORIGIN
    return (
        Placement(
            mode=mode,
            offset_x=_float(data.get("offset_x"), 0.0),
            offset_y=_float(data.get("offset_y"), 0.0),
        ),
        warnings,
    )


def _float(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _float_or_none(value) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _bool_or_none(value) -> Optional[bool]:
    if value is None:
        return None
    return bool(value)
