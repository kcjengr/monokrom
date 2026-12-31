"""Unit tests for the DXF geometry helpers."""
import math

import pytest

from monokrom.plasma.dxf.geometry import (
    Arc,
    Circle,
    Line,
    Point,
    circle_circle_intersections,
    distance,
    flatten_primitive,
    line_circle_intersections,
    line_line_intersection,
    nearest_point_on_path,
    nearest_point_on_primitive,
    point_in_polygon,
    point_tangent_at_fraction,
    polyline_signed_area,
    primitive_intersections,
    primitive_bbox,
    primitive_length,
    primitive_point_at,
    primitive_start,
    primitive_end,
    reverse_primitive,
    rotate_closed_path,
    segments_intersect,
    segments_to_polyline,
    slice_path,
    slice_primitive,
)


def test_line_helpers_and_reverse():
    line = Line(Point(0, 0), Point(10, 5))
    assert distance(primitive_start(line), Point(0, 0)) == 0
    assert distance(primitive_end(line), Point(10, 5)) == 0
    assert primitive_length(line) == pytest.approx(math.hypot(10, 5))
    assert distance(primitive_point_at(line, 0.5), Point(5, 2.5)) == 0
    rev = reverse_primitive(line)
    assert rev == Line(Point(10, 5), Point(0, 0))


def test_arc_helpers_direction_and_length():
    arc = Arc(Point(0, 0), 10, 0.0, math.pi / 2.0)
    assert distance(primitive_start(arc), Point(10, 0)) == pytest.approx(0, abs=1e-9)
    assert distance(primitive_end(arc), Point(0, 10)) == pytest.approx(0, abs=1e-9)
    assert primitive_length(arc) == pytest.approx(math.pi * 5)
    rev = reverse_primitive(arc)
    assert distance(primitive_start(rev), Point(0, 10)) == pytest.approx(0, abs=1e-9)
    assert rev.sweep == pytest.approx(-math.pi / 2.0)


def test_circle_helpers_and_direction():
    ccw = Circle(Point(1, 2), 5, ccw=True)
    cw = Circle(Point(1, 2), 5, ccw=False)
    assert distance(primitive_start(ccw), Point(6, 2)) == 0
    assert distance(primitive_point_at(ccw, 0.25), Point(1, 7)) == pytest.approx(0, abs=1e-9)
    assert distance(primitive_point_at(cw, 0.25), Point(1, -3)) == pytest.approx(0, abs=1e-9)
    assert primitive_length(ccw) == pytest.approx(2 * math.pi * 5)


def test_flatten_arc_tolerance_controls_points():
    arc = Arc(Point(0, 0), 50, 0.0, math.pi)
    coarse = flatten_primitive(arc, tolerance=1.0)
    fine = flatten_primitive(arc, tolerance=0.01)
    assert len(fine) > len(coarse)
    assert distance(coarse[0], Point(50, 0)) == pytest.approx(0, abs=1e-9)
    assert distance(coarse[-1], Point(-50, 0)) == pytest.approx(0, abs=1e-9)


def test_circle_flatten_closes_and_area():
    circle = Circle(Point(0, 0), 10)
    points = flatten_primitive(circle, 0.05)
    assert distance(points[0], points[-1]) < 1e-9
    # Drop the duplicated close point for the polygon area.
    area = polyline_signed_area(points[:-1])
    assert area == pytest.approx(math.pi * 100, rel=0.01)


def test_polygon_contains_point():
    square = [Point(0, 0), Point(10, 0), Point(10, 10), Point(0, 10)]
    assert polyline_signed_area(square) == pytest.approx(100.0)
    assert point_in_polygon(square, Point(5, 5))
    assert not point_in_polygon(square, Point(15, 5))


def test_intersections():
    a = Line(Point(0, 0), Point(10, 0))
    b = Line(Point(5, -5), Point(5, 5))
    assert line_line_intersection(a.start, a.end, b.start, b.end) == Point(5, 0)
    assert segments_intersect(a.start, a.end, b.start, b.end)
    assert not segments_intersect(
        a.start, a.end, Point(0, 1), Point(10, 1)
    )
    assert segments_intersect(
        Point(0, 0), Point(10, 0), Point(10, 0), Point(15, 0)
    )

    circle = Circle(Point(0, 0), 5)
    pts = line_circle_intersections(Point(-10, 0), Point(10, 0), Point(0, 0), 5)
    assert {round(p.x, 6) for p in pts} == {-5.0, 5.0}
    assert all(abs(p.y) < 1e-9 for p in pts)

    pts = circle_circle_intersections(Point(0, 0), 5, Point(8, 0), 5)
    assert len(pts) == 2
    assert all(abs(p.x - 4) < 1e-9 for p in pts)

    arc = Arc(Point(0, 0), 5, 0.0, math.pi / 2.0)
    line_hit = Line(Point(0, 0), Point(5, 0))
    hits = primitive_intersections(arc, line_hit)
    assert len(hits) == 1
    assert distance(hits[0], Point(5, 0)) < 1e-9

    line_miss = Line(Point(-5, 0), Point(0, 0))
    assert primitive_intersections(arc, line_miss) == []


def test_primitive_bbox_for_arc_uses_extrema():
    arc = Arc(Point(0, 0), 10, math.pi / 2.0, math.pi)
    bbox = primitive_bbox(arc)
    assert bbox[0] == pytest.approx(-10.0, abs=1e-6)
    assert bbox[1] == pytest.approx(-10.0, abs=1e-6)
    assert bbox[2] == pytest.approx(0.0, abs=1e-6)
    assert bbox[3] == pytest.approx(10.0, abs=1e-6)


def test_nearest_point_on_primitive_and_path():
    line = Line(Point(0, 0), Point(10, 0))
    p, t = nearest_point_on_primitive(line, Point(3, 4))
    assert distance(p, Point(3, 0)) < 1e-9
    assert t == pytest.approx(0.3)

    arc = Arc(Point(0, 0), 10, 0.0, math.pi / 2.0)
    p, t = nearest_point_on_primitive(arc, Point(10, 10))
    assert distance(p, Point(10 * math.cos(math.pi / 4), 10 * math.sin(math.pi / 4))) < 1e-6
    assert t == pytest.approx(0.5)

    path = [Line(Point(0, 0), Point(10, 0)), Line(Point(10, 0), Point(10, 10))]
    fraction, p = nearest_point_on_path(path, Point(10, 2.5))
    total = 20.0
    assert fraction == pytest.approx(12.5 / total)
    assert distance(p, Point(10, 2.5)) < 1e-9


def test_point_tangent_at_fraction_on_path():
    path = [Line(Point(0, 0), Point(10, 0)), Arc(Point(10, 5), 5, -math.pi / 2, math.pi / 2)]
    total = 10.0 + math.pi / 2.0 * 5.0
    point, tangent = point_tangent_at_fraction(path, 10.0 / total)
    assert distance(point, Point(10, 0)) < 1e-9
    assert tangent.x == pytest.approx(1.0)
    assert tangent.y == pytest.approx(0.0, abs=1e-9)
    point, tangent = point_tangent_at_fraction(path, (10.0 + math.pi / 4.0 * 5.0) / total)
    assert distance(point, Point(10 + 5 * math.sqrt(2) / 2, 5 - 5 * math.sqrt(2) / 2)) < 1e-6
    assert tangent.x == pytest.approx(math.sqrt(2) / 2)
    assert tangent.y == pytest.approx(math.sqrt(2) / 2)
    point, tangent = point_tangent_at_fraction(path, 1.0)
    assert distance(point, Point(15, 5)) < 1e-6
    assert tangent.x == pytest.approx(0.0, abs=1e-9)
    assert tangent.y == pytest.approx(1.0)


def test_slice_primitive_and_path():
    line = Line(Point(0, 0), Point(10, 0))
    piece = slice_primitive(line, 0.2, 0.7)
    assert piece == Line(Point(2, 0), Point(7, 0))

    arc = Arc(Point(0, 0), 10, 0.0, math.pi)
    piece = slice_primitive(arc, 0.25, 0.5)
    assert isinstance(piece, Arc)
    assert piece.start_angle == pytest.approx(math.pi / 4)
    assert piece.sweep == pytest.approx(math.pi / 4)

    circle = Circle(Point(0, 0), 5)
    piece = slice_primitive(circle, 0.0, 0.25)
    assert isinstance(piece, Arc)
    assert piece.start_angle == pytest.approx(0.0)
    assert piece.sweep == pytest.approx(math.pi / 2)

    path = [Line(Point(0, 0), Point(10, 0)), Line(Point(10, 0), Point(10, 10))]
    sliced = slice_path(path, 0.25, 0.75)
    assert len(sliced) == 2
    assert distance(primitive_start(sliced[0]), Point(5, 0)) < 1e-9
    assert distance(primitive_end(sliced[-1]), Point(10, 5)) < 1e-9


def test_rotate_closed_path():
    path = [
        Line(Point(0, 0), Point(10, 0)),
        Line(Point(10, 0), Point(10, 10)),
        Line(Point(10, 10), Point(0, 10)),
        Line(Point(0, 10), Point(0, 0)),
    ]
    rotated = rotate_closed_path(path, 0.25)
    assert distance(primitive_start(rotated[0]), Point(10, 0)) < 1e-9
    assert len(rotated) == 4
    total_length = sum(primitive_length(s) for s in rotated)
    assert total_length == pytest.approx(40.0)

    rotated = rotate_closed_path(path, 0.125)
    assert distance(primitive_start(rotated[0]), Point(5, 0)) < 1e-9
    assert len(rotated) == 5


def test_segments_to_polyline_skips_duplicate_join_points():
    segments = [
        Line(Point(0, 0), Point(10, 0)),
        Line(Point(10, 0), Point(10, 10)),
    ]
    points = segments_to_polyline(segments, tolerance=0.1)
    assert len(points) == 3
