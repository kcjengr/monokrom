"""Origin placement calculations and toolpath translation."""
from __future__ import annotations

from typing import Optional

from .geometry import (
    Arc,
    Circle,
    Line,
    Point,
    Primitive,
    bbox_union,
    segments_bbox,
)
from .model import (
    ContourOverride,
    DxfModel,
    Lead,
    Operation,
    Placement,
    PlacementMode,
    Toolpath,
    ToolpathCut,
)

BBox = tuple[float, float, float, float]


def cut_bbox(
    model: DxfModel,
    overrides: Optional[dict[str, ContourOverride]] = None,
) -> Optional[BBox]:
    """Return the nominal bounding box of all effective cut contours."""
    overrides = overrides or {}
    boxes: list[BBox] = []
    for contour in model.contours:
        override = overrides.get(contour.id)
        if override is not None:
            if override.ignored:
                continue
            operation = (
                override.operation
                if override.operation is not None
                else contour.operation
            )
        else:
            operation = contour.operation
        if operation is not Operation.CUT:
            continue
        if contour.segments:
            boxes.append(segments_bbox(contour.segments))
    if not boxes:
        return None
    return bbox_union(boxes)


def placement_translation(
    placement: Placement, bbox: Optional[BBox]
) -> tuple[float, float]:
    """Return the ``(dx, dy)`` translation applied to output geometry."""
    if placement.mode is PlacementMode.DXF_ORIGIN:
        return 0.0, 0.0
    if bbox is None:
        return 0.0, 0.0
    min_x, min_y, max_x, max_y = bbox
    if placement.mode is PlacementMode.BOTTOM_LEFT:
        return -min_x, -min_y
    if placement.mode is PlacementMode.BOTTOM_RIGHT:
        return -max_x, -min_y
    if placement.mode is PlacementMode.TOP_LEFT:
        return -min_x, -max_y
    if placement.mode is PlacementMode.TOP_RIGHT:
        return -max_x, -max_y
    if placement.mode is PlacementMode.CENTER:
        return -(min_x + max_x) / 2.0, -(min_y + max_y) / 2.0
    if placement.mode is PlacementMode.CUSTOM_OFFSET:
        return placement.offset_x - min_x, placement.offset_y - min_y
    return 0.0, 0.0


def origin_marker_point(
    placement: Placement, bbox: Optional[BBox]
) -> Point:
    """Return the DXF-space point that maps to machine (0, 0)."""
    dx, dy = placement_translation(placement, bbox)
    return Point(-dx, -dy)


def translate_point(p: Point, dx: float, dy: float) -> Point:
    return Point(p.x + dx, p.y + dy)


def translate_primitive(primitive: Primitive, dx: float, dy: float) -> Primitive:
    if isinstance(primitive, Line):
        return Line(
            translate_point(primitive.start, dx, dy),
            translate_point(primitive.end, dx, dy),
        )
    if isinstance(primitive, Arc):
        return Arc(
            translate_point(primitive.center, dx, dy),
            primitive.radius,
            primitive.start_angle,
            primitive.sweep,
        )
    return Circle(
        translate_point(primitive.center, dx, dy),
        primitive.radius,
        primitive.ccw,
    )


def translate_segments(
    segments: list[Primitive], dx: float, dy: float
) -> list[Primitive]:
    return [translate_primitive(segment, dx, dy) for segment in segments]


def _translate_lead(lead: Optional[Lead], dx: float, dy: float) -> Optional[Lead]:
    if lead is None:
        return None
    pierce = lead.pierce_point
    return Lead(
        segments=translate_segments(lead.segments, dx, dy),
        pierce_point=(
            (pierce[0] + dx, pierce[1] + dy) if pierce is not None else None
        ),
        valid=lead.valid,
        warnings=list(lead.warnings),
    )


def translate_toolpath(toolpath: Toolpath, dx: float, dy: float) -> Toolpath:
    """Return a translated copy of ``toolpath``; the original is unchanged."""
    cuts: list[ToolpathCut] = []
    for cut in toolpath.cuts:
        cuts.append(
            ToolpathCut(
                contour_id=cut.contour_id,
                layer=cut.layer,
                segments=translate_segments(cut.segments, dx, dy),
                role=cut.role,
                closed=cut.closed,
                order_index=cut.order_index,
                start_fraction=cut.start_fraction,
                lead_in=_translate_lead(cut.lead_in, dx, dy),
                lead_out=_translate_lead(cut.lead_out, dx, dy),
                warnings=list(cut.warnings),
                depth=cut.depth,
                contour_index=cut.contour_index,
                kerf_compensated=cut.kerf_compensated,
                cut_style=cut.cut_style,
                cut_runs=(
                    [translate_segments(run, dx, dy) for run in cut.cut_runs]
                    if cut.cut_runs is not None
                    else None
                ),
                cut_gaps=(
                    [translate_segments(gap, dx, dy) for gap in cut.cut_gaps]
                    if cut.cut_gaps is not None
                    else None
                ),
                run_leads=(
                    [
                        (
                            _translate_lead(lead_in, dx, dy),
                            _translate_lead(lead_out, dx, dy),
                        )
                        for lead_in, lead_out in cut.run_leads
                    ]
                    if cut.run_leads is not None
                    else None
                ),
                tabs=list(cut.tabs),
                tab_width=cut.tab_width,
                tab_primary=cut.tab_primary,
                perforate_count=cut.perforate_count,
                perforate_gap=cut.perforate_gap,
            )
        )
    return Toolpath(cuts=cuts, warnings=list(toolpath.warnings))
