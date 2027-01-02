"""Unit tests for layer-level no-kerf compensation."""
import re

import ezdxf
import pytest

from monokrom.plasma.dxf.gcode import emit_gcode
from monokrom.plasma.dxf.geometry import Circle, Line, Point, segments_bbox
from monokrom.plasma.dxf.model import (
    Contour,
    DxfModel,
    LayerInfo,
    LeadSettings,
    Operation,
    ProcessSnapshot,
    Role,
    ToolpathCut,
)
from monokrom.plasma.dxf.pipeline import build_toolpath
from monokrom.plasma.dxf.presets import load_presets
from monokrom.plasma.dxf.project import SidecarData, load_sidecar, save_sidecar
from monokrom.plasma.dxf.settings import default_generation_settings
from monokrom.plasma.dxf.workspace import DxfWorkspaceState


def _square(x0, y0, x1, y1):
    return [
        Line(Point(x0, y0), Point(x1, y0)),
        Line(Point(x1, y0), Point(x1, y1)),
        Line(Point(x1, y1), Point(x0, y1)),
        Line(Point(x0, y1), Point(x0, y0)),
    ]


def _model(no_kerf=False):
    layer = LayerInfo("CUT", entity_count=2, no_kerf_compensation=no_kerf)
    outer = Contour(
        id="outer",
        layer="CUT",
        segments=_square(0, 0, 100, 100),
        closed=True,
        index=0,
        operation=Operation.CUT,
    )
    hole = Contour(
        id="hole",
        layer="CUT",
        segments=[Circle(Point(50, 50), 10)],
        closed=True,
        index=1,
        operation=Operation.CUT,
    )
    return DxfModel(
        source_path="test.dxf",
        source_units="mm",
        machine_metric=True,
        layers=[layer],
        contours=[outer, hole],
    )


def test_no_kerf_layer_skips_offset_and_marks_toolpath():
    process = ProcessSnapshot(metric=True, kerf=2.0)
    settings = default_generation_settings(True)
    settings.lead_settings = LeadSettings(lead_in_enabled=False)

    normal = build_toolpath(_model(False), process, settings)
    by_id = {c.contour_id: c for c in normal.cuts}
    assert by_id["outer"].kerf_compensated is True
    assert segments_bbox(by_id["outer"].segments) == pytest.approx(
        (-1.0, -1.0, 101.0, 101.0)
    )
    assert isinstance(by_id["hole"].segments[0], Circle)
    assert by_id["hole"].segments[0].radius == pytest.approx(9.0)

    no_kerf = build_toolpath(_model(True), process, settings)
    by_id = {c.contour_id: c for c in no_kerf.cuts}
    assert by_id["outer"].kerf_compensated is False
    assert segments_bbox(by_id["outer"].segments) == pytest.approx(
        (0.0, 0.0, 100.0, 100.0)
    )
    assert isinstance(by_id["hole"].segments[0], Circle)
    assert by_id["hole"].segments[0].radius == pytest.approx(10.0)
    assert by_id["hole"].kerf_compensated is False


def test_gcode_splits_uncompensated_full_circle_hole():
    process = ProcessSnapshot(metric=True, kerf=2.0, feed_rate=900.0)
    circle = Circle(Point(0, 0), 10, ccw=True)
    cut_compensated = ToolpathCut(
        contour_id="hole",
        layer="CUT",
        segments=[circle],
        role=Role.HOLE,
        closed=True,
        kerf_compensated=True,
    )
    cut_uncompensated = ToolpathCut(
        contour_id="hole",
        layer="CUT",
        segments=[circle],
        role=Role.HOLE,
        closed=True,
        kerf_compensated=False,
    )
    from monokrom.plasma.dxf.model import Toolpath

    text_comp = "".join(emit_gcode(Toolpath(cuts=[cut_compensated]), process))
    assert re.search(r"G3 I[-0-9.]+ J[-0-9.]+\n", text_comp)
    text_uncomp = "".join(emit_gcode(Toolpath(cuts=[cut_uncompensated]), process))
    assert not re.search(r"G3 I[-0-9.]+ J[-0-9.]+\n", text_uncomp)
    # Two half-circle G3 moves with explicit endpoints are emitted instead.
    g3_lines = [line for line in text_uncomp.splitlines() if line.startswith("G3 ")]
    assert len(g3_lines) == 2
    assert all(" X" in line and " Y" in line for line in g3_lines)


def test_sidecar_and_presets_store_layer_no_kerf(tmp_path):
    path = str(tmp_path / "part.dxf")
    data = SidecarData(layer_no_kerf={"CUT": True})
    assert save_sidecar(path, data) is None
    loaded, warnings, error = load_sidecar(path)
    assert error is None and warnings == []
    assert loaded.layer_no_kerf == {"CUT": True}


def _write_dxf(tmp_path, name="part.dxf"):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    for a, b in (
        ((0, 0), (100, 0)),
        ((100, 0), (100, 100)),
        ((100, 100), (0, 100)),
        ((0, 100), (0, 0)),
    ):
        msp.add_line(a, b, dxfattribs={"layer": "CUT"})
    msp.add_circle((50, 50), 10, dxfattribs={"layer": "CUT"})
    path = tmp_path / name
    doc.saveas(path)
    return path


def test_state_undo_sidecar_and_preset_for_layer_no_kerf(tmp_path):
    path = _write_dxf(tmp_path)
    presets_path = tmp_path / "presets.json"
    state = DxfWorkspaceState(presets_path=presets_path)
    state.load_file(
        str(path),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    assert state.layer_no_kerf["CUT"] is False
    state.set_layer_no_kerf("CUT", True)
    assert state.layer_no_kerf["CUT"] is True
    assert all(not c.kerf_compensated for c in state.toolpath.cuts)
    assert all(
        c.kerf_compensated is False for c in state.toolpath.cuts
    )
    sidecar, warnings, error = load_sidecar(str(path))
    assert error is None
    assert sidecar.layer_no_kerf.get("CUT") is True
    presets, warnings, error = load_presets(presets_path)
    assert error is None
    assert presets.layer_no_kerf.get("CUT") is True

    state.undo()
    assert state.layer_no_kerf["CUT"] is False
    assert all(c.kerf_compensated for c in state.toolpath.cuts)
    state.redo()
    assert state.layer_no_kerf["CUT"] is True

    # A new file inherits the global preset.
    other = _write_dxf(tmp_path, "other.dxf")
    state2 = DxfWorkspaceState(presets_path=presets_path)
    state2.load_file(
        str(other),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    assert state2.layer_no_kerf["CUT"] is True
