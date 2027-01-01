"""Unit tests for DXF origin placement and toolpath translation."""
from types import SimpleNamespace

import ezdxf
import pytest

from monokrom.plasma.dxf.geometry import Arc, Circle, Line, Point, distance
from monokrom.plasma.dxf.model import (
    Contour,
    ContourOverride,
    DxfModel,
    LayerInfo,
    Lead,
    Operation,
    Placement,
    PlacementMode,
    ProcessSnapshot,
    Role,
    Toolpath,
    ToolpathCut,
)
from monokrom.plasma.dxf.placement import (
    cut_bbox,
    origin_marker_point,
    placement_translation,
    translate_primitive,
    translate_segments,
    translate_toolpath,
)
from monokrom.plasma.dxf.project import SidecarData, load_sidecar, save_sidecar
from monokrom.plasma.dxf.serialize import placement_from_dict, placement_to_dict
from monokrom.plasma.dxf.workspace import DxfWorkspaceState

BBOX = (-10.0, 5.0, 40.0, 50.0)


def _model(contours, layers=None):
    return DxfModel(
        source_path="test.dxf",
        source_units="mm",
        machine_metric=True,
        layers=layers or [LayerInfo("CUT", entity_count=len(contours))],
        contours=contours,
    )


def _contour(cid, segments, closed=True, layer="CUT", operation=Operation.CUT):
    return Contour(
        id=cid,
        layer=layer,
        segments=segments,
        closed=closed,
        operation=operation,
    )


def test_cut_bbox_uses_active_cut_contours_only():
    outer = _contour("outer", [Line(Point(-10, 5), Point(40, 50))])
    ignored_layer = _contour(
        "ignored", [Line(Point(-100, -100), Point(200, 200))],
        operation=Operation.IGNORE,
    )
    ignored_override = _contour(
        "override", [Line(Point(60, 60), Point(70, 70))]
    )
    circle = _contour("circle", [Circle(Point(0, 20), 5)])
    model = _model([outer, ignored_layer, ignored_override, circle])
    bbox = cut_bbox(
        model,
        overrides={"override": ContourOverride(ignored=True)},
    )
    assert bbox == pytest.approx((-10.0, 5.0, 40.0, 50.0))


def test_cut_bbox_none_when_no_cut_geometry():
    contour = _contour(
        "ignored", [Line(Point(0, 0), Point(1, 0))],
        operation=Operation.IGNORE,
    )
    assert cut_bbox(_model([contour])) is None


@pytest.mark.parametrize(
    "mode,translation,marker",
    [
        (PlacementMode.DXF_ORIGIN, (0.0, 0.0), (0.0, 0.0)),
        (PlacementMode.BOTTOM_LEFT, (10.0, -5.0), (-10.0, 5.0)),
        (PlacementMode.BOTTOM_RIGHT, (-40.0, -5.0), (40.0, 5.0)),
        (PlacementMode.TOP_LEFT, (10.0, -50.0), (-10.0, 50.0)),
        (PlacementMode.TOP_RIGHT, (-40.0, -50.0), (40.0, 50.0)),
        (PlacementMode.CENTER, (-15.0, -27.5), (15.0, 27.5)),
    ],
)
def test_placement_translation_and_marker_for_modes(mode, translation, marker):
    placement = Placement(mode=mode)
    assert placement_translation(placement, BBOX) == pytest.approx(translation)
    point = origin_marker_point(placement, BBOX)
    assert distance(point, Point(*marker)) < 1e-9


def test_custom_offset_places_bottom_left_at_requested_coordinates():
    placement = Placement(
        mode=PlacementMode.CUSTOM_OFFSET, offset_x=100.0, offset_y=200.0
    )
    assert placement_translation(placement, BBOX) == pytest.approx((110.0, 195.0))
    marker = origin_marker_point(placement, BBOX)
    # Machine origin maps to DXF (-110, -195).
    assert distance(marker, Point(-110.0, -195.0)) < 1e-9
    # (0, 0) offset is equivalent to bottom-left.
    zero = Placement(mode=PlacementMode.CUSTOM_OFFSET)
    assert placement_translation(zero, BBOX) == pytest.approx((10.0, -5.0))
    assert origin_marker_point(zero, BBOX) == Point(-10.0, 5.0)


def test_placement_with_no_bbox_falls_back_to_no_translation():
    placement = Placement(mode=PlacementMode.TOP_RIGHT)
    assert placement_translation(placement, None) == (0.0, 0.0)
    assert origin_marker_point(placement, None) == Point(0.0, 0.0)


def test_translate_primitive_segments_and_toolpath_preserve_original():
    line = Line(Point(0, 0), Point(10, 0))
    arc = Arc(Point(5, 5), 3, 0.25, 1.0)
    circle = Circle(Point(-2, 4), 2)
    assert translate_primitive(line, 3, -4) == Line(Point(3, -4), Point(13, -4))
    moved_arc = translate_primitive(arc, 3, -4)
    assert moved_arc.center == Point(8, 1)
    assert moved_arc.radius == arc.radius
    assert moved_arc.start_angle == arc.start_angle
    assert moved_arc.sweep == arc.sweep
    moved_circle = translate_primitive(circle, 3, -4)
    assert moved_circle.center == Point(1, 0)
    assert moved_circle.radius == 2

    segments = [line, arc, circle]
    translated = translate_segments(segments, 1, 2)
    assert distance(translated[0].start, Point(1, 2)) < 1e-9
    assert translated[1].center == Point(6, 7)
    assert translated[2].center == Point(-1, 6)
    assert line.start == Point(0, 0)

    cut = ToolpathCut(
        contour_id="c1",
        layer="CUT",
        segments=segments,
        role=Role.OUTER,
        closed=True,
        order_index=2,
        start_fraction=0.25,
        lead_in=Lead(
            segments=[Line(Point(0, 0), Point(1, 0))],
            pierce_point=(0.0, 0.0),
            valid=True,
        ),
        lead_out=Lead(segments=[Line(Point(10, 0), Point(12, 0))]),
        depth=1,
        contour_index=2,
    )
    toolpath = Toolpath(cuts=[cut], warnings=[])
    moved = translate_toolpath(toolpath, -5, 10)
    moved_cut = moved.cuts[0]
    assert moved_cut.contour_id == "c1"
    assert moved_cut.order_index == 2
    assert moved_cut.start_fraction == 0.25
    assert distance(moved_cut.segments[0].start, Point(-5, 10)) < 1e-9
    assert distance(moved_cut.lead_in.segments[0].start, Point(-5, 10)) < 1e-9
    assert moved_cut.lead_in.pierce_point == (-5.0, 10.0)
    assert distance(moved_cut.lead_out.segments[0].end, Point(7, 10)) < 1e-9
    # Original toolpath is not modified.
    assert cut.segments[0].start == Point(0, 0)
    assert cut.lead_in.pierce_point == (0.0, 0.0)


def test_placement_serialization_and_legacy_sidecar_default(tmp_path):
    placement = Placement(
        mode=PlacementMode.CUSTOM_OFFSET, offset_x=12.5, offset_y=-3.25
    )
    assert placement_to_dict(placement) == {
        "mode": "custom_offset",
        "offset_x": 12.5,
        "offset_y": -3.25,
    }
    parsed, warnings = placement_from_dict(placement_to_dict(placement))
    assert warnings == []
    assert parsed == placement

    legacy, warnings = placement_from_dict(None)
    assert warnings == []
    assert legacy == Placement()
    bad, warnings = placement_from_dict({"mode": "sideways"})
    assert warnings
    assert bad.mode is PlacementMode.DXF_ORIGIN

    path = str(tmp_path / "part.dxf")
    data = SidecarData(placement=placement)
    assert save_sidecar(path, data) is None
    loaded, warnings, error = load_sidecar(path)
    assert error is None and warnings == []
    assert loaded.placement == placement


def _write_shifted_dxf(tmp_path, name="shifted.dxf"):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    for a, b in (
        ((-50, -30), (50, -30)),
        ((50, -30), (50, 70)),
        ((50, 70), (-50, 70)),
        ((-50, 70), (-50, -30)),
    ):
        msp.add_line(a, b, dxfattribs={"layer": "CUT"})
    path = tmp_path / name
    doc.saveas(path)
    return path


def test_state_placement_undo_persistence_and_gcode_translation(tmp_path):
    path = _write_shifted_dxf(tmp_path)
    presets_path = tmp_path / "presets.json"
    state = DxfWorkspaceState(presets_path=presets_path)
    result = state.load_file(
        str(path),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    assert result.model is not None
    assert state.placement_bbox == pytest.approx((-50.0, -30.0, 50.0, 70.0))
    assert state.placement_offset == (0.0, 0.0)
    assert state.origin_marker == Point(0.0, 0.0)

    baseline = "".join(state.generate_lines())
    state.set_placement(Placement(mode=PlacementMode.BOTTOM_LEFT))
    assert state.placement_offset == pytest.approx((50.0, 30.0))
    assert state.origin_marker == Point(-50.0, -30.0)
    placed = "".join(state.generate_lines())
    assert placed != baseline
    # The first rapid move is shifted by the placement translation.
    import re

    before = re.search(r"G0 X([-0-9.]+) Y([-0-9.]+)", baseline)
    after = re.search(r"G0 X([-0-9.]+) Y([-0-9.]+)", placed)
    assert before and after
    assert float(after.group(1)) == pytest.approx(float(before.group(1)) + 50.0, abs=1e-4)
    assert float(after.group(2)) == pytest.approx(float(before.group(2)) + 30.0, abs=1e-4)

    data, warnings, error = load_sidecar(str(path))
    assert error is None
    assert data.placement.mode is PlacementMode.BOTTOM_LEFT

    state.set_placement(
        Placement(
            mode=PlacementMode.CUSTOM_OFFSET, offset_x=10.0, offset_y=20.0
        )
    )
    assert state.placement_offset == pytest.approx((60.0, 50.0))
    assert state.origin_marker == Point(-60.0, -50.0)
    state.undo()
    assert state.placement.mode is PlacementMode.BOTTOM_LEFT
    state.undo()
    assert state.placement.mode is PlacementMode.DXF_ORIGIN
    assert state.placement_offset == (0.0, 0.0)

    state2 = DxfWorkspaceState(presets_path=presets_path)
    state2.load_file(
        str(path),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    assert state2.placement.mode is PlacementMode.DXF_ORIGIN
