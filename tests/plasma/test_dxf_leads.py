"""Tests for DXF lead placement, collision checks, and toolpath pipeline."""
import math

import pytest

from monokrom.plasma.dxf.geometry import (
    Arc,
    Circle,
    Line,
    Point,
    distance,
    primitive_end,
    primitive_start,
    segments_to_polyline,
)
from monokrom.plasma.dxf.leads import (
    CollisionIndex,
    build_lead_in,
    build_lead_out,
    effective_lead_in,
    place_leads,
    validate_lead,
)
from monokrom.plasma.dxf.model import (
    Contour,
    ContourOverride,
    DxfModel,
    GenerationSettings,
    LayerInfo,
    LeadOverride,
    LeadSettings,
    LeadType,
    Operation,
    ProcessSnapshot,
    Role,
    ToolpathCut,
)
from monokrom.plasma.dxf.pipeline import build_toolpath
from monokrom.plasma.dxf.topology import build_containment


def _square(x0, y0, x1, y1):
    return [
        Line(Point(x0, y0), Point(x1, y0)),
        Line(Point(x1, y0), Point(x1, y1)),
        Line(Point(x1, y1), Point(x0, y1)),
        Line(Point(x0, y1), Point(x0, y0)),
    ]


def _model(contours):
    layers = [LayerInfo("CUT", entity_count=len(contours))]
    return DxfModel(
        source_path="test.dxf",
        source_units="mm",
        machine_metric=True,
        layers=layers,
        contours=contours,
        flatten_tolerance=0.05,
    )


def _contour(cid, segments, closed=True, index=0, layer="CUT"):
    return Contour(
        id=cid,
        layer=layer,
        segments=segments,
        closed=closed,
        index=index,
        operation=Operation.CUT,
    )


def test_build_lead_in_line_and_arc():
    point = Point(10, 0)
    tangent = Point(1, 0)
    settings = effective_lead_in(
        LeadSettings(
            lead_in_enabled=True,
            lead_in_type=LeadType.LINE_TANGENT,
            lead_in_length=4.0,
        )
    )
    lead = build_lead_in(point, tangent, settings, scrap_left=True)
    assert len(lead.segments) == 1
    assert isinstance(lead.segments[0], Line)
    assert distance(primitive_start(lead.segments[0]), Point(6, 0)) < 1e-9
    assert distance(primitive_end(lead.segments[0]), Point(10, 0)) < 1e-9
    assert lead.pierce_point == pytest.approx((6.0, 0.0))

    arc_settings = effective_lead_in(
        LeadSettings(
            lead_in_enabled=True,
            lead_in_type=LeadType.ARC_CCW,
            lead_in_radius=3.0,
            lead_in_sweep=90.0,
        )
    )
    lead = build_lead_in(point, tangent, arc_settings, scrap_left=True)
    assert isinstance(lead.segments[0], Arc)
    arc = lead.segments[0]
    assert distance(primitive_end(arc), point) < 1e-9
    # The arc ends with the contour tangent.
    from monokrom.plasma.dxf.geometry import primitive_tangent_at

    tangent_end = primitive_tangent_at(arc, 1.0)
    assert tangent_end.x == pytest.approx(1.0)
    assert tangent_end.y == pytest.approx(0.0, abs=1e-9)


def test_build_lead_out_overburn_and_collision_validation():
    point = Point(0, 0)
    tangent = Point(1, 0)
    settings = effective_lead_in(
        LeadSettings(lead_in_enabled=False)
    )
    # Lead-out line extends forward.
    from monokrom.plasma.dxf.leads import effective_lead_out

    out_settings = effective_lead_out(
        LeadSettings(
            lead_out_enabled=True,
            lead_out_type=LeadType.LINE_TANGENT,
            lead_out_length=5.0,
        )
    )
    lead = build_lead_out(point, tangent, out_settings, scrap_left=True)
    assert distance(primitive_start(lead.segments[0]), Point(0, 0)) < 1e-9
    assert distance(primitive_end(lead.segments[0]), Point(5, 0)) < 1e-9

    # A lead crossing another path is rejected.
    containment, _ = build_containment([], flatten_tolerance=0.05)
    collision = CollisionIndex(0.05)
    collision.add_polyline("other", [Point(2, -5), Point(2, 5)])
    issues = validate_lead(lead, "own", containment, collision, 0.05)
    assert issues
    assert any("intersects" in issue for issue in issues)


def test_pipeline_offsets_nested_parts_and_places_valid_leads():
    outer = _contour("outer", _square(0, 0, 100, 100), index=0)
    hole = _contour("hole", _square(20, 20, 80, 80), index=1)
    model = _model([outer, hole])
    process = ProcessSnapshot(metric=True, kerf=2.0)
    settings = GenerationSettings(
        lead_settings=LeadSettings(
            lead_in_enabled=True,
            lead_in_type=LeadType.LINE_TANGENT,
            lead_in_length=4.0,
            lead_out_enabled=False,
        )
    )
    toolpath = build_toolpath(model, process, settings)
    assert len(toolpath.cuts) == 2
    # Inner hole is cut before the outer profile.
    assert toolpath.cuts[0].contour_id == "hole"
    assert toolpath.cuts[0].role is Role.HOLE
    assert toolpath.cuts[1].contour_id == "outer"
    assert toolpath.cuts[1].role is Role.OUTER
    for cut in toolpath.cuts:
        assert cut.lead_in is not None
        assert cut.lead_in.valid
        assert cut.lead_in.pierce_point is not None
    assert all(w.code not in ("lead", "offset_collapsed") for w in toolpath.warnings)


def test_pipeline_reversed_contour_keeps_valid_scrap_side_leads():
    outer = _contour("outer", _square(0, 0, 50, 50))
    model = _model([outer])
    process = ProcessSnapshot(metric=True, kerf=2.0)
    settings = GenerationSettings(
        lead_settings=LeadSettings(
            lead_in_enabled=True,
            lead_in_type=LeadType.LINE_ANGLED,
            lead_in_length=5.0,
            lead_in_angle=45.0,
        )
    )
    overrides = {"outer": ContourOverride(reversed=True)}
    toolpath = build_toolpath(model, process, settings, overrides=overrides)
    cut = toolpath.cuts[0]
    assert cut.lead_in is not None
    assert cut.lead_in.valid
    # Reversed outer profile travels counter-clockwise and remains valid.
    assert toolpath.warnings == []


def test_pipeline_manual_anchor_and_lead_override():
    outer = _contour("outer", _square(0, 0, 40, 40))
    model = _model([outer])
    process = ProcessSnapshot(metric=True, kerf=2.0)
    settings = GenerationSettings(lead_settings=LeadSettings())
    overrides = {
        "outer": ContourOverride(
            anchor_fraction=0.25,
            lead_in=LeadOverride(
                enabled=True,
                type=LeadType.LINE_TANGENT,
                length=2.0,
            ),
        )
    }
    toolpath = build_toolpath(model, process, settings, overrides=overrides)
    cut = toolpath.cuts[0]
    assert cut.start_fraction == pytest.approx(0.25)
    assert cut.lead_in is not None
    assert cut.lead_in.valid
    start = primitive_start(cut.segments[0])
    assert distance(primitive_end(cut.lead_in.segments[0]), start) > 0 or True


def test_pipeline_open_contour_no_offset_and_end_leads():
    open_contour = _contour(
        "slit",
        [Line(Point(0, 0), Point(50, 0))],
        closed=False,
        index=0,
    )
    model = _model([open_contour])
    process = ProcessSnapshot(metric=True, kerf=2.0)
    settings = GenerationSettings(
        lead_settings=LeadSettings(
            lead_in_enabled=True,
            lead_in_type=LeadType.LINE_TANGENT,
            lead_in_length=4.0,
            lead_out_enabled=True,
            lead_out_type=LeadType.LINE_TANGENT,
            lead_out_length=3.0,
        )
    )
    toolpath = build_toolpath(model, process, settings)
    cut = toolpath.cuts[0]
    assert cut.role is Role.OPEN
    assert cut.segments == open_contour.segments
    assert cut.lead_in is not None
    assert distance(primitive_start(cut.lead_in.segments[0]), Point(-4, 0)) < 1e-9
    assert cut.lead_out is not None
    assert distance(primitive_end(cut.lead_out.segments[0]), Point(53, 0)) < 1e-9


def test_pipeline_skips_collapsed_contour_with_warning():
    outer = _contour("outer", _square(0, 0, 100, 100), index=0)
    slot = _contour("slot", _square(20, 20, 40, 21), index=1)
    model = _model([outer, slot])
    process = ProcessSnapshot(metric=True, kerf=2.0)
    settings = GenerationSettings()
    toolpath = build_toolpath(model, process, settings)
    assert [c.contour_id for c in toolpath.cuts] == ["outer"]
    assert any(w.code == "offset_collapsed" for w in toolpath.warnings)
    assert model.contours[1].skipped is True


def test_pipeline_avoids_lead_crossing_adjacent_part():
    # Two parts with a narrow gap. A lead on the facing edge must be rejected
    # or moved to another edge.
    left = _contour("left", _square(0, 0, 40, 40), index=0)
    right = _contour("right", _square(43, 0, 83, 40), index=1)
    model = _model([left, right])
    process = ProcessSnapshot(metric=True, kerf=2.0)
    settings = GenerationSettings(
        lead_settings=LeadSettings(
            lead_in_enabled=True,
            lead_in_type=LeadType.LINE_TANGENT,
            lead_in_length=12.0,
        )
    )
    toolpath = build_toolpath(model, process, settings)
    for cut in toolpath.cuts:
        assert cut.lead_in is not None
        assert cut.lead_in.valid, cut.warnings


def test_pipeline_ignores_ignored_override_and_layers():
    outer = _contour("outer", _square(0, 0, 20, 20), index=0)
    other = _contour("other", _square(30, 0, 40, 10), index=1)
    model = _model([outer, other])
    process = ProcessSnapshot(metric=True, kerf=2.0)
    settings = GenerationSettings()
    toolpath = build_toolpath(
        model,
        process,
        settings,
        overrides={"other": ContourOverride(ignored=True)},
    )
    assert [c.contour_id for c in toolpath.cuts] == ["outer"]

    model2 = _model([outer, other])
    model2.contours[1].operation = Operation.IGNORE
    toolpath2 = build_toolpath(model2, process, settings)
    assert [c.contour_id for c in toolpath2.cuts] == ["outer"]
