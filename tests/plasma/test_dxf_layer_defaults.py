"""Unit tests for layer-level default lead and cut-style settings."""
import copy

import ezdxf
import pytest

from monokrom.plasma.dxf.geometry import Line, Point, distance
from monokrom.plasma.dxf.leads import effective_lead_in
from monokrom.plasma.dxf.model import (
    Contour,
    ContourOverride,
    CutStyle,
    CutStyleOverride,
    DxfModel,
    LayerDefaults,
    LayerInfo,
    LeadOverride,
    LeadSettings,
    LeadType,
    Operation,
    PerforatePlacement,
    PerforateSettings,
    ProcessSnapshot,
)
from monokrom.plasma.dxf.pipeline import build_toolpath
from monokrom.plasma.dxf.presets import Presets, load_presets, save_presets
from monokrom.plasma.dxf.project import SidecarData, load_sidecar, save_sidecar
from monokrom.plasma.dxf.serialize import (
    layer_defaults_from_dict,
    layer_defaults_to_dict,
)
from monokrom.plasma.dxf.settings import default_generation_settings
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


def _open_model(length=100.0, defaults=None):
    contour = Contour(
        id="slit",
        layer="CUT",
        segments=[Line(Point(0, 0), Point(length, 0))],
        closed=False,
        index=0,
        operation=Operation.CUT,
    )
    layer = LayerInfo(
        "CUT",
        entity_count=1,
        defaults=defaults or LayerDefaults(),
    )
    return DxfModel(
        source_path="test.dxf",
        source_units="mm",
        machine_metric=True,
        layers=[layer],
        contours=[contour],
    )


def test_layer_default_cut_style_perforate_auto_counts_per_contour():
    defaults = LayerDefaults(
        cut_style=CutStyleOverride(
            style=CutStyle.PERFORATE,
            perforate=PerforateSettings(
                cut_size=20.0,
                cut_count=99,
                placement=PerforatePlacement.CENTER,
            ),
        )
    )
    model = _open_model(100.0, defaults)
    process = ProcessSnapshot(metric=True, kerf=2.0)
    toolpath = build_toolpath(
        model, process, default_generation_settings(True)
    )
    cut = toolpath.cuts[0]
    assert cut.cut_style is CutStyle.PERFORATE
    # Layer defaults auto-calculate count per contour (ignoring stored count).
    assert cut.perforate_count == 3
    assert cut.perforate_gap == pytest.approx(10.0)
    assert not toolpath.warnings

    # Explicit Normal override on the contour overrides the layer default.
    model2 = _open_model(100.0, defaults)
    toolpath2 = build_toolpath(
        model2,
        process,
        default_generation_settings(True),
        overrides={
            "slit": ContourOverride(
                cut_style=CutStyleOverride(style=CutStyle.NORMAL)
            )
        },
    )
    assert toolpath2.cuts[0].cut_style is CutStyle.NORMAL
    assert toolpath2.cuts[0].cut_runs is None

    # Explicit Perforate override keeps its pinned count.
    model3 = _open_model(100.0, defaults)
    toolpath3 = build_toolpath(
        model3,
        process,
        default_generation_settings(True),
        overrides={
            "slit": ContourOverride(
                cut_style=CutStyleOverride(
                    style=CutStyle.PERFORATE,
                    perforate=PerforateSettings(
                        cut_size=20.0,
                        cut_count=1,
                        placement=PerforatePlacement.CENTER,
                    ),
                )
            )
        },
    )
    assert toolpath3.cuts[0].perforate_count == 1


def test_layer_default_cut_style_perforate_skips_closed_contours():
    defaults = LayerDefaults(
        cut_style=CutStyleOverride(
            style=CutStyle.PERFORATE,
            perforate=PerforateSettings(cut_size=20.0),
        )
    )
    contour = Contour(
        id="closed",
        layer="CUT",
        segments=[
            Line(Point(0, 0), Point(50, 0)),
            Line(Point(50, 0), Point(50, 50)),
            Line(Point(50, 50), Point(0, 50)),
            Line(Point(0, 50), Point(0, 0)),
        ],
        closed=True,
        index=0,
        operation=Operation.CUT,
    )
    model = DxfModel(
        source_path="test.dxf",
        source_units="mm",
        machine_metric=True,
        layers=[LayerInfo("CUT", entity_count=1, defaults=defaults)],
        contours=[contour],
    )
    toolpath = build_toolpath(
        model,
        ProcessSnapshot(metric=True, kerf=2.0),
        default_generation_settings(True),
    )
    assert toolpath.cuts[0].cut_style is CutStyle.NORMAL
    assert any(w.code == "perforation_closed" for w in toolpath.warnings)


def test_layer_default_lead_overrides_precedence():
    settings = LeadSettings(lead_in_type=LeadType.LINE_TANGENT, lead_in_length=4.0)
    layer_override = LeadOverride(enabled=True, type=LeadType.LINE_ANGLED, length=10.0, angle=30.0)
    contour_override = LeadOverride(length=2.0)
    effective = effective_lead_in(settings, contour_override, layer_override)
    assert effective.enabled is True
    assert effective.type is LeadType.LINE_ANGLED
    assert effective.length == pytest.approx(2.0)
    assert effective.angle == pytest.approx(30.0)

    defaults = LayerDefaults(lead_in=layer_override)
    model = _open_model(100.0, defaults)
    process = ProcessSnapshot(metric=True, kerf=2.0)
    toolpath = build_toolpath(
        model, process, default_generation_settings(True)
    )
    lead = toolpath.cuts[0].lead_in
    assert lead is not None and lead.segments
    segment = lead.segments[0]
    assert distance(segment.start, segment.end) == pytest.approx(10.0)

    model2 = _open_model(100.0, defaults)
    toolpath2 = build_toolpath(
        model2,
        process,
        default_generation_settings(True),
        overrides={"slit": ContourOverride(lead_in=contour_override)},
    )
    lead2 = toolpath2.cuts[0].lead_in
    assert lead2 is not None and lead2.segments
    segment2 = lead2.segments[0]
    assert distance(segment2.start, segment2.end) == pytest.approx(2.0)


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
