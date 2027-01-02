"""Unit tests for DXF toolpath visual annotation helpers."""
import math

import pytest

from monokrom.plasma.dxf.annotation import arrow_placements, arrow_size, path_length
from monokrom.plasma.dxf.geometry import Arc, Circle, Line, Point, distance
from monokrom.plasma.dxf.model import Role, ToolpathCut


def _cut(segments, closed=False, start_fraction=0.0):
    return ToolpathCut(
        contour_id="c",
        layer="CUT",
        segments=segments,
        role=Role.OPEN if not closed else Role.OUTER,
        closed=closed,
        start_fraction=start_fraction,
    )


def test_arrow_placements_open_line_one_arrow_in_middle():
    cut = _cut([Line(Point(0, 0), Point(100, 0))])
    placements = arrow_placements(cut, spacing=200)
    assert len(placements) == 1
    point, tangent = placements[0]
    assert distance(point, Point(50, 0)) < 1e-6
    assert tangent.x == pytest.approx(1.0)
    assert tangent.y == pytest.approx(0.0, abs=1e-9)


def test_arrow_placements_capped_for_long_path():
    cut = _cut([Line(Point(0, 0), Point(1000, 0))])
    placements = arrow_placements(cut, spacing=10, max_arrows=8)
    assert len(placements) == 8
    xs = [p.x for p, _ in placements]
    assert xs == sorted(xs)
    assert xs[0] > 0 and xs[-1] < 1000
    assert all(t.x == pytest.approx(1.0) for _, t in placements)


def test_arrow_placements_follow_closed_start_rotation():
    square = [
        Line(Point(0, 0), Point(10, 0)),
        Line(Point(10, 0), Point(10, 10)),
        Line(Point(10, 10), Point(0, 10)),
        Line(Point(0, 10), Point(0, 0)),
    ]
    cut = _cut(square, closed=True, start_fraction=0.25)
    placements = arrow_placements(cut, spacing=5, max_arrows=4)
    assert len(placements) == 4
    # At 0.25 along the path the cut starts at (10, 0), so the first arrow
    # is on the right-hand upward segment and points up.
    first_point, first_tangent = placements[0]
    assert distance(first_point, Point(10, 5)) < 1e-6
    assert first_tangent.x == pytest.approx(0.0, abs=1e-9)
    assert first_tangent.y == pytest.approx(1.0)


def test_arrow_placements_on_perforated_cut_runs():
    cut = ToolpathCut(
        contour_id="p",
        layer="CUT",
        segments=[Line(Point(0, 0), Point(100, 0))],
        role=Role.OPEN,
        closed=False,
        cut_runs=[
            [Line(Point(10, 0), Point(30, 0))],
            [Line(Point(70, 0), Point(90, 0))],
        ],
    )
    placements = arrow_placements(cut, spacing=1000)
    assert len(placements) == 2
    assert distance(placements[0][0], Point(20, 0)) < 1e-6
    assert distance(placements[1][0], Point(80, 0)) < 1e-6
    assert all(t.x == pytest.approx(1.0) for _, t in placements)


def test_arrow_placements_circle_and_empty_path():
    circle = Circle(Point(0, 0), 10)
    cut = _cut([circle], closed=True)
    placements = arrow_placements(cut, spacing=10, max_arrows=8)
    assert len(placements) >= 1
    point, tangent = placements[0]
    assert abs(distance(point, Point(0, 0)) - 10) < 1e-6
    assert abs(math.hypot(tangent.x, tangent.y) - 1.0) < 1e-9
    assert arrow_placements(_cut([]), spacing=10) == []


def test_arrow_size_scales_with_kerf_and_extent():
    assert arrow_size(2.0, 10.0) == pytest.approx(5.0)
    assert arrow_size(0.0, 1000.0) == pytest.approx(12.0)
    assert arrow_size(0.0, 0.0) > 0
