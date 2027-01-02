"""Per-file DXF sidecar persistence next to the DXF."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .model import ContourOverride, LayerDefaults, LeadSettings, Placement
from .serialize import (
    layer_defaults_from_dict,
    layer_defaults_to_dict,
    lead_settings_from_dict,
    lead_settings_to_dict,
    override_from_dict,
    override_to_dict,
    placement_from_dict,
    placement_to_dict,
)

SIDECAR_SUFFIX = ".mkrom.json"
SIDECAR_VERSION = 1


def sidecar_path(dxf_path: str) -> Path:
    path = Path(os.path.expanduser(str(dxf_path)))
    return path.with_name(path.name + SIDECAR_SUFFIX)


@dataclass
class SidecarData:
    version: int = SIDECAR_VERSION
    source: Optional[str] = None
    units: Optional[str] = None
    kerf_width: Optional[float] = None
    layer_order: list[str] = field(default_factory=list)
    layer_operations: dict[str, str] = field(default_factory=dict)
    layer_no_kerf: dict[str, bool] = field(default_factory=dict)
    layer_defaults: dict[str, LayerDefaults] = field(default_factory=dict)
    contours: dict[str, ContourOverride] = field(default_factory=dict)
    lead_settings: Optional[LeadSettings] = None
    tab_width: Optional[float] = None
    placement: Placement = field(default_factory=Placement)

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "source": self.source,
            "units": self.units,
            "kerf_width": self.kerf_width,
            "layer_order": list(self.layer_order),
            "layer_operations": dict(self.layer_operations),
            "layer_no_kerf": dict(self.layer_no_kerf),
            "layer_defaults": {
                name: layer_defaults_to_dict(defaults) or {}
                for name, defaults in self.layer_defaults.items()
            },
            "contours": {
                contour_id: override_to_dict(override)
                for contour_id, override in self.contours.items()
                if not override.is_empty()
            },
            "lead_settings": (
                lead_settings_to_dict(self.lead_settings)
                if self.lead_settings is not None
                else None
            ),
            "tab_width": self.tab_width,
            "placement": placement_to_dict(self.placement),
        }

    @classmethod
    def from_dict(cls, data: dict) -> tuple["SidecarData", list[str]]:
        warnings: list[str] = []
        if not isinstance(data, dict):
            return cls(), ["Sidecar is not a JSON object"]
        version = data.get("version", SIDECAR_VERSION)
        if version != SIDECAR_VERSION:
            warnings.append(f"Unsupported sidecar version {version}; using known fields")
        layer_order: list[str] = []
        raw_order = data.get("layer_order", [])
        if isinstance(raw_order, list):
            for name in raw_order:
                if isinstance(name, str) and name not in layer_order:
                    layer_order.append(name)
        layer_operations: dict[str, str] = {}
        raw_layers = data.get("layer_operations", {})
        if isinstance(raw_layers, dict):
            for name, op in raw_layers.items():
                if isinstance(name, str) and isinstance(op, str):
                    layer_operations[name] = op
        layer_no_kerf: dict[str, bool] = {}
        raw_no_kerf = data.get("layer_no_kerf", {})
        if isinstance(raw_no_kerf, dict):
            for name, value in raw_no_kerf.items():
                if isinstance(name, str):
                    layer_no_kerf[name] = bool(value)
        layer_defaults: dict[str, LayerDefaults] = {}
        raw_defaults = data.get("layer_defaults", {})
        if isinstance(raw_defaults, dict):
            for name, raw_value in raw_defaults.items():
                if not isinstance(name, str):
                    continue
                layer_defaults[name] = (
                    layer_defaults_from_dict(raw_value) or LayerDefaults()
                )
        contours: dict[str, ContourOverride] = {}
        raw_contours = data.get("contours", {})
        if isinstance(raw_contours, dict):
            for contour_id, raw_override in raw_contours.items():
                if not isinstance(contour_id, str):
                    continue
                override = override_from_dict(raw_override)
                if override is not None:
                    contours[contour_id] = override
        lead_settings = None
        raw_leads = data.get("lead_settings")
        if raw_leads is not None:
            lead_settings = lead_settings_from_dict(raw_leads)
        tab_width = data.get("tab_width")
        try:
            tab_width = max(0.0, float(tab_width)) if tab_width is not None else None
        except (TypeError, ValueError):
            tab_width = None
        placement, placement_warnings = placement_from_dict(data.get("placement"))
        warnings.extend(placement_warnings)
        kerf = data.get("kerf_width")
        try:
            kerf = float(kerf) if kerf is not None else None
        except (TypeError, ValueError):
            kerf = None
        return (
            cls(
                version=SIDECAR_VERSION,
                source=data.get("source"),
                units=data.get("units"),
                kerf_width=kerf,
                layer_order=layer_order,
                layer_operations=layer_operations,
                layer_no_kerf=layer_no_kerf,
                layer_defaults=layer_defaults,
                contours=contours,
                lead_settings=lead_settings,
                tab_width=tab_width,
                placement=placement,
            ),
            warnings,
        )


def load_sidecar(dxf_path: str) -> tuple[SidecarData, list[str], Optional[str]]:
    path = sidecar_path(dxf_path)
    if not path.exists():
        return SidecarData(), [], None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return SidecarData(), [], f"Could not read sidecar {path.name}: {exc}"
    data, warnings = SidecarData.from_dict(raw)
    return data, warnings, None


def save_sidecar(dxf_path: str, data: SidecarData) -> Optional[str]:
    """Atomically write the sidecar; return an error message or None."""
    path = sidecar_path(dxf_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(path.name + ".tmp")
        temp_path.write_text(
            json.dumps(data.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        os.replace(temp_path, path)
    except OSError as exc:
        return f"Could not save sidecar {path.name}: {exc}"
    return None
