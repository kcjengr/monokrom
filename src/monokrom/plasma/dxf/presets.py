"""Global DXF layer and lead-default presets stored in the user config dir."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .model import LayerDefaults, LeadSettings, Operation
from .serialize import (
    layer_defaults_from_dict,
    layer_defaults_to_dict,
    lead_settings_from_dict,
    lead_settings_to_dict,
    parse_operation,
)

PRESETS_VERSION = 1


def default_presets_path() -> Path:
    config_home = os.environ.get("XDG_CONFIG_HOME")
    if not config_home:
        config_home = os.path.join(os.path.expanduser("~"), ".config")
    return Path(config_home) / "monokrom" / "dxf-presets.json"


@dataclass
class Presets:
    version: int = PRESETS_VERSION
    layer_operations: dict[str, str] = field(default_factory=dict)
    lead_settings: Optional[LeadSettings] = None
    tab_width: Optional[float] = None
    layer_no_kerf: dict[str, bool] = field(default_factory=dict)
    layer_defaults: dict[str, LayerDefaults] = field(default_factory=dict)

    def operation_for(self, layer_name: str) -> Optional[Operation]:
        raw = self.layer_operations.get(layer_name)
        return parse_operation(raw) if raw is not None else None

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "layer_operations": dict(self.layer_operations),
            "lead_settings": (
                lead_settings_to_dict(self.lead_settings)
                if self.lead_settings is not None
                else None
            ),
            "tab_width": self.tab_width,
            "layer_no_kerf": dict(self.layer_no_kerf),
            "layer_defaults": {
                name: data
                for name, defaults in self.layer_defaults.items()
                if (data := layer_defaults_to_dict(defaults)) is not None
            },
        }

    @classmethod
    def from_dict(cls, data: dict) -> tuple["Presets", list[str]]:
        warnings: list[str] = []
        if not isinstance(data, dict):
            return cls(), ["Presets file is not a JSON object"]
        layers: dict[str, str] = {}
        raw_layers = data.get("layer_operations", {})
        if isinstance(raw_layers, dict):
            for name, op in raw_layers.items():
                if isinstance(name, str) and parse_operation(op) is not None:
                    layers[name] = str(op)
        lead_settings = None
        raw_leads = data.get("lead_settings")
        if raw_leads is not None:
            lead_settings = lead_settings_from_dict(raw_leads)
        tab_width = data.get("tab_width")
        try:
            tab_width = max(0.0, float(tab_width)) if tab_width is not None else None
        except (TypeError, ValueError):
            tab_width = None
        no_kerf: dict[str, bool] = {}
        raw_no_kerf = data.get("layer_no_kerf", {})
        if isinstance(raw_no_kerf, dict):
            for name, value in raw_no_kerf.items():
                if isinstance(name, str):
                    no_kerf[name] = bool(value)
        layer_defaults: dict[str, LayerDefaults] = {}
        raw_defaults = data.get("layer_defaults", {})
        if isinstance(raw_defaults, dict):
            for name, raw_value in raw_defaults.items():
                if not isinstance(name, str):
                    continue
                parsed = layer_defaults_from_dict(raw_value)
                if parsed is not None:
                    layer_defaults[name] = parsed
        return (
            cls(
                layer_operations=layers,
                lead_settings=lead_settings,
                tab_width=tab_width,
                layer_no_kerf=no_kerf,
                layer_defaults=layer_defaults,
            ),
            warnings,
        )


def load_presets(path: Optional[Path] = None) -> tuple[Presets, list[str], Optional[str]]:
    path = Path(path) if path is not None else default_presets_path()
    if not path.exists():
        return Presets(), [], None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return Presets(), [], f"Could not read presets {path.name}: {exc}"
    data, warnings = Presets.from_dict(raw)
    return data, warnings, None


def save_presets(presets: Presets, path: Optional[Path] = None) -> Optional[str]:
    path = Path(path) if path is not None else default_presets_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(path.name + ".tmp")
        temp_path.write_text(
            json.dumps(presets.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        os.replace(temp_path, path)
    except OSError as exc:
        return f"Could not save presets {path.name}: {exc}"
    return None
