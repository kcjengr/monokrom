"""Tests for DXF topology, kerf offsetting, and cut ordering."""
import pytest

from monokrom.plasma.dxf.geometry import (
    Arc,
    Circle,
    Line,
    Point,
    distance,
    primitive_end,
    primitive_start,
    segments_area,
    segments_bbox,
)
from monokrom.plasma.dxf.model import Contour, Role, ToolpathCut
from monokrom.plasma.dxf.offset import offset_contour
from monokrom.plasma.dxf.order import order_cuts
from monokrom.plasma.dxf.topology import build_containment, parts


def _square(x0, y0, x1, y1):
    return [
        Line(Point(x0, y0), Point(x1, y0)),
        Line(Point(x1, y0), Point(x1, y1)),
        Line(Point(x1, y1), Point(x0, y1)),
        Line(Point(x0, y1), Point(x0, y0)),
    ]


def _contour(cid, segments, closed=True, layer="CUT", index=0):
    return Contour(
        id=cid,
        layer=layer,
        segments=segments,
        closed=closed,
        index=index,
    )


def test_nested_containment_depth_parity_and_material():
    outer = _contour("outer", _square(0, 0, 100, 100), index=0)
    hole = _contour("hole", _square(20, 20, 80, 80), index=1)
    island = _contour("island", _square(40, 40, 60, 60), index=2)
    slit = _contour(
        "slit",
        [Line(Point(5, 5), Point(15, 15))],
        closed=False,
        index=3,
    )
    contours = [outer, hole, island, slit]
    containment, warnings = build_containment(contours, flatten_tolerance=0.05)
    assert warnings == []
    assert outer.depth == 0 and outer.role is Role.OUTER
    assert hole.depth == 1 and hole.role is Role.HOLE
    assert island.depth == 2 and island.role is Role.OUTER
    assert slit.depth is None and slit.role is Role.OPEN
    assert containment.point_in_material(Point(10, 10))
    assert not containment.point_in_material(Point(30, 30))
    assert containment.point_in_material(Point(50, 50))
    assert not containment.point_in_material(Point(-10, -10))
    groups = parts(contours, containment)
    assert len(groups) == 1
    assert {c.id for c in groups[0]} == {"outer", "hole", "island"}


def test_role_override_flips_offset_side():
    from monokrom.plasma.dxf.model import ContourOverride

    outer = _contour("outer", _square(0, 0, 10, 10))
    containment, warnings = build_containment(
        [outer],
        flatten_tolerance=0.05,
        overrides={"outer": ContourOverride(role=Role.HOLE)},
    )
    assert outer.role is Role.HOLE
    assert warnings == []


def test_offset_outer_square_rounds_corners_outward():
    segments = _square(0, 0, 10, 10)
    result, warnings = offset_contour(segments, Role.OUTER, 1.0)
    assert warnings == []
    assert result is not None
    assert sum(isinstance(s, Line) for s in result) == 4
    assert sum(isinstance(s, Arc) for s in result) == 4
    bbox = segments_bbox(result)
    assert bbox == pytest.approx((-1.0, -1.0, 11.0, 11.0))
    assert segments_area(result) < 0  # outer profiles are clockwise
    arcs = [s for s in result if isinstance(s, Arc)]
    for arc in arcs:
        assert arc.radius == pytest.approx(1.0)
        assert arc.sweep == pytest.approx(-1.5707963267948966)


def test_offset_hole_square_trims_corners_inward():
    segments = _square(0, 0, 10, 10)
    result, warnings = offset_contour(segments, Role.HOLE, 1.0)
    assert warnings == []
    assert result is not None
    assert len(result) == 4
    assert all(isinstance(s, Line) for s in result)
    bbox = segments_bbox(result)
    assert bbox == pytest.approx((1.0, 1.0, 9.0, 9.0))
    assert segments_area(result) > 0  # holes are counter-clockwise


def test_offset_circle_by_role():
    circle = Circle(Point(0, 0), 10.0)
    outer, warnings = offset_contour([circle], Role.OUTER, 1.5)
    assert warnings == []
    assert outer is not None and len(outer) == 1
    assert isinstance(outer[0], Circle)
    assert outer[0].radius == pytest.approx(11.5)
    assert outer[0].ccw is False

    hole, warnings = offset_contour([circle], Role.HOLE, 1.5)
    assert warnings == []
    assert hole is not None and len(hole) == 1
    assert hole[0].radius == pytest.approx(8.5)
    assert hole[0].ccw is True


def test_offset_collapsing_hole_warns_and_skips():
    slot = [
        Line(Point(0, 0), Point(20, 0)),
        Line(Point(20, 0), Point(20, 1)),
        Line(Point(20, 1), Point(0, 1)),
        Line(Point(0, 1), Point(0, 0)),
    ]
    result, warnings = offset_contour(slot, Role.HOLE, 1.0)
    assert result is None
    assert warnings


def test_offset_open_chain_is_unchanged():
    open_segments = [Line(Point(0, 0), Point(10, 0))]
    result, warnings = offset_contour(open_segments, Role.OPEN, 2.0)
    assert result == open_segments
    assert warnings == []


def test_offset_line_arc_contour_preserves_arcs():
    # A closed D shape: straight left edge plus a semicircular right cap.
    path = [
        Line(Point(0, 10), Point(0, 0)),
        Arc(Point(0, 5), 5, -1.5707963267948966, 3.141592653589793),
    ]
    result, warnings = offset_contour(path, Role.OUTER, 0.5)
    assert result is not None
    assert any(isinstance(s, Arc) for s in result)
    assert not warnings


def test_offset_degenerate_zero_area_warns():
    segments = [
        Line(Point(0, 0), Point(10, 0)),
        Line(Point(10, 0), Point(0, 0)),
    ]
    result, warnings = offset_contour(segments, Role.OUTER, 1.0)
    assert result is None
    assert warnings


def test_order_puts_internal_deepest_open_then_external_per_layer():
    cuts = [
        ToolpathCut("outer", "CUT", [], Role.OUTER, True, depth=0, contour_index=0),
        ToolpathCut("hole2", "CUT", [], Role.HOLE, True, depth=1, contour_index=2),
        ToolpathCut("hole1", "CUT", [], Role.HOLE, True, depth=1, contour_index=1),
        ToolpathCut("open", "CUT", [], Role.OPEN, False, contour_index=0),
        ToolpathCut("other", "OTHER", [], Role.OUTER, True, depth=0, contour_index=0),
        ToolpathCut("island", "CUT", [], Role.OUTER, True, depth=2, contour_index=3),
    ]
    ordered = order_cuts(cuts, ["CUT", "OTHER"])
    assert [c.contour_id for c in ordered] == [
        "island",
        "hole1",
        "hole2",
        "open",
        "outer",
        "other",
    ]
    assert [c.order_index for c in ordered] == list(range(len(ordered)))


def test_order_layer_order_beats_containment_and_layers_group_all_categories():
    cuts = [
        ToolpathCut(
            "early_outer", "FIRST", [], Role.OUTER, True, depth=0, contour_index=0
        ),
        ToolpathCut(
            "early_open", "FIRST", [], Role.OPEN, False, contour_index=1
        ),
        ToolpathCut(
            "early_hole", "FIRST", [], Role.HOLE, True, depth=1, contour_index=2
        ),
        ToolpathCut(
            "late_hole", "SECOND", [], Role.HOLE, True, depth=1, contour_index=0
        ),
        ToolpathCut(
            "late_outer", "SECOND", [], Role.OUTER, True, depth=0, contour_index=1
        ),
    ]
    ordered = order_cuts(cuts, ["FIRST", "SECOND"])
    assert [c.contour_id for c in ordered] == [
        "early_hole",
        "early_open",
        "early_outer",
        "late_hole",
        "late_outer",
    ]
