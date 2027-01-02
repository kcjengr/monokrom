"""Unit tests for layer-level default lead and cut-style settings."""
import copy

import ezdxf
import pytest

from monokrom.plasma.dxf.model import (
    CutStyle,
    CutStyleOverride,
    LayerDefaults,
    LeadOverride,
    LeadType,
    PerforatePlacement,
    PerforateSettings,
    ProcessSnapshot,
)
from monokrom.plasma.dxf.presets import Presets, load_presets, save_presets
from monokrom.plasma.dxf.project import SidecarData, load_sidecar, save_sidecar
from monokrom.plasma.dxf.serialize import (
    layer_defaults_from_dict,
    layer_defaults_to_dict,
)
from monokrom.plasma.dxf.workspace import DxfWorkspaceState


def _defaults():
    return LayerDefaults(
        lead_in=LeadOverride(
            enabled=True, type=LeadType.ARC_CW, length=7.0
        ),
        lead_out=LeadOverride(enabled=False),
        cut_style=CutStyleOverride(
            style=CutStyle.PERFORATE,
            perforate=PerforateSettings(
                cut_size=12.0, cut_count=0, placement=PerforatePlacement.ENDS
            ),
        ),
    )


def test_layer_defaults_serialization_round_trip():
    defaults = _defaults()
    data = layer_defaults_to_dict(defaults)
    assert data["lead_in"]["type"] == "arc_cw"
    assert data["lead_out"]["enabled"] is False
    assert data["cut_style"]["style"] == "perforate"
    assert data["cut_style"]["perforate"]["placement"] == "ends"
    parsed = layer_defaults_from_dict(data)
    assert parsed == defaults
    assert layer_defaults_to_dict(LayerDefaults()) is None
    assert layer_defaults_from_dict({"cut_style": {"style": "normal"}}) == LayerDefaults(
        cut_style=CutStyleOverride(style=CutStyle.NORMAL)
    )


def test_presets_and_sidecar_store_layer_defaults(tmp_path):
    defaults = _defaults()
    presets_path = tmp_path / "presets.json"
    presets = Presets(layer_defaults={"CUT": defaults})
    assert save_presets(presets, presets_path) is None
    loaded, warnings, error = load_presets(presets_path)
    assert error is None and warnings == []
    assert loaded.layer_defaults["CUT"] == defaults

    dxf_path = str(tmp_path / "part.dxf")
    sidecar = SidecarData(layer_defaults={"CUT": defaults, "EMPTY": LayerDefaults()})
    assert save_sidecar(dxf_path, sidecar) is None
    loaded_sidecar, warnings, error = load_sidecar(dxf_path)
    assert error is None and warnings == []
    assert loaded_sidecar.layer_defaults["CUT"] == defaults
    assert loaded_sidecar.layer_defaults["EMPTY"].is_empty()


def _write_dxf(tmp_path, name="part.dxf"):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    msp.add_line((0, 0), (100, 0), dxfattribs={"layer": "CUT"})
    path = tmp_path / name
    doc.saveas(path)
    return path


def test_state_layer_defaults_undo_sidecar_preset_and_reload(tmp_path):
    path = _write_dxf(tmp_path)
    presets_path = tmp_path / "presets.json"
    defaults = _defaults()
    state = DxfWorkspaceState(presets_path=presets_path)
    state.load_file(
        str(path),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    assert state.layer_defaults["CUT"].is_empty()
    state.set_layer_defaults("CUT", defaults)
    assert state.layer_defaults["CUT"] == defaults
    cut_layer = next(layer for layer in state.model.layers if layer.name == "CUT")
    assert cut_layer.defaults == defaults

    sidecar, _, error = load_sidecar(str(path))
    assert error is None
    assert sidecar.layer_defaults["CUT"] == defaults
    presets, _, error = load_presets(presets_path)
    assert error is None
    assert presets.layer_defaults["CUT"] == defaults

    state.undo()
    assert state.layer_defaults["CUT"].is_empty()
    state.redo()
    assert state.layer_defaults["CUT"] == defaults

    # Preset applies to a new file.
    other = _write_dxf(tmp_path, "other.dxf")
    state2 = DxfWorkspaceState(presets_path=presets_path)
    state2.load_file(
        str(other),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    assert state2.layer_defaults["CUT"] == defaults

    # Sidecar entry overrides the global preset, including an explicit empty.
    state2.set_layer_defaults("CUT", LayerDefaults())
    state3 = DxfWorkspaceState(presets_path=presets_path)
    state3.load_file(
        str(other),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    assert state3.layer_defaults["CUT"].is_empty()
