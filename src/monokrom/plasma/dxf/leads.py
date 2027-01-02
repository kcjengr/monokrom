"""Lead-in/lead-out geometry, placement, and collision validation."""
from __future__ import annotations

from dataclasses import dataclass, field
from math import atan2, cos, pi, radians, sin
from typing import Iterable, Optional, Sequence

from .geometry import (
    Arc,
    Circle,
    Line,
    Point,
    Primitive,
    distance,
    point_tangent_at_fraction,
    primitive_end,
    primitive_length,
    primitive_point_at,
    primitive_start,
    primitive_tangent_at,
    rotate_closed_path,
    rotate_vector,
    segments_bbox,
    segments_intersect,
    segments_to_polyline,
    slice_path,
    unit,
)
from .model import (
    ContourOverride,
    DxfWarning,
    Lead,
    LeadOverride,
    LeadSettings,
    LeadType,
    Role,
    ToolpathCut,
)
from .topology import Containment


@dataclass
class EffectiveLeadIn:
    enabled: bool
    type: LeadType
    length: float
    radius: float
    angle: float
    sweep: float


@dataclass
class EffectiveLeadOut:
    enabled: bool
    type: LeadType
    length: float
    radius: float
    angle: float
    sweep: float
    overburn_length: float


def _merge_lead_overrides(
    base: Optional[LeadOverride], override: Optional[LeadOverride]
) -> LeadOverride:
    if base is None:
        return override or LeadOverride()
    if override is None:
        return base
    return LeadOverride(
        enabled=(
            override.enabled if override.enabled is not None else base.enabled
        ),
        type=override.type if override.type is not None else base.type,
        length=override.length if override.length is not None else base.length,
        radius=override.radius if override.radius is not None else base.radius,
        angle=override.angle if override.angle is not None else base.angle,
        sweep=override.sweep if override.sweep is not None else base.sweep,
    )


def effective_lead_in(
    settings: LeadSettings,
    override: Optional[LeadOverride] = None,
    layer_override: Optional[LeadOverride] = None,
) -> EffectiveLeadIn:
    override = _merge_lead_overrides(layer_override, override)
    return EffectiveLeadIn(
        enabled=override.enabled if override.enabled is not None else settings.lead_in_enabled,
        type=override.type if override.type is not None else settings.lead_in_type,
        length=override.length if override.length is not None else settings.lead_in_length,
        radius=override.radius if override.radius is not None else settings.lead_in_radius,
        angle=override.angle if override.angle is not None else settings.lead_in_angle,
        sweep=override.sweep if override.sweep is not None else settings.lead_in_sweep,
    )


def effective_lead_out(
    settings: LeadSettings,
    override: Optional[LeadOverride] = None,
    layer_override: Optional[LeadOverride] = None,
) -> EffectiveLeadOut:
    override = _merge_lead_overrides(layer_override, override)
    return EffectiveLeadOut(
        enabled=override.enabled if override.enabled is not None else settings.lead_out_enabled,
        type=override.type if override.type is not None else settings.lead_out_type,
        length=override.length if override.length is not None else settings.lead_out_length,
        radius=override.radius if override.radius is not None else settings.lead_out_radius,
        angle=override.angle if override.angle is not None else 45.0,
        sweep=override.sweep if override.sweep is not None else settings.lead_out_sweep,
        overburn_length=(
            override.length
            if override.length is not None
            else settings.overburn_length
        ),
    )


def _tangent_arc(
    point: Point,
    tangent: Point,
    direction_sign: int,
    radius: float,
    sweep_degrees: float,
    lead_in: bool,
) -> Arc:
    normal_left = rotate_vector(tangent, pi / 2.0)
    if direction_sign > 0:
        center = point + normal_left * radius
    else:
        center = point - normal_left * radius
    angle_at_point = atan2(point.y - center.y, point.x - center.x)
    sweep = direction_sign * radians(sweep_degrees)
    if lead_in:
        start_angle = angle_at_point - sweep
    else:
        start_angle = angle_at_point
    return Arc(center, radius, start_angle, sweep)


def build_lead_in(
    point: Point,
    tangent: Point,
    settings: EffectiveLeadIn,
    scrap_left: bool,
) -> Lead:
    if not settings.enabled or settings.type is LeadType.NONE:
        return Lead()
    length = max(0.0, settings.length)
    segments: list[Primitive] = []
    if settings.type is LeadType.LINE_TANGENT:
        if length > 1e-9:
            segments = [Line(point - tangent * length, point)]
    elif settings.type is LeadType.LINE_ANGLED:
        sign = -1.0 if scrap_left else 1.0
        direction = rotate_vector(tangent, sign * radians(settings.angle))
        pierce = point - direction * length
        segments = [Line(pierce, point)]
    elif settings.type in (LeadType.ARC_CW, LeadType.ARC_CCW):
        direction_sign = 1 if settings.type is LeadType.ARC_CCW else -1
        if settings.radius > 1e-9 and settings.sweep > 1e-9:
            segments = [
                _tangent_arc(
                    point,
                    tangent,
                    direction_sign,
                    settings.radius,
                    settings.sweep,
                    lead_in=True,
                )
            ]
    if not segments:
        return Lead()
    pierce_point = primitive_start(segments[0])
    return Lead(
        segments=segments,
        pierce_point=(pierce_point.x, pierce_point.y),
        valid=True,
    )


def build_lead_out(
    point: Point,
    tangent: Point,
    settings: EffectiveLeadOut,
    scrap_left: bool,
    overburn_segments: Optional[list[Primitive]] = None,
) -> Lead:
    if not settings.enabled or settings.type is LeadType.NONE:
        return Lead()
    segments: list[Primitive] = []
    if settings.type is LeadType.OVERBURN:
        if overburn_segments:
            segments = list(overburn_segments)
    elif settings.type is LeadType.LINE_TANGENT:
        length = max(0.0, settings.length)
        if length > 1e-9:
            segments = [Line(point, point + tangent * length)]
    elif settings.type is LeadType.LINE_ANGLED:
        sign = 1.0 if scrap_left else -1.0
        direction = rotate_vector(tangent, sign * radians(settings.angle))
        segments = [Line(point, point + direction * max(0.0, settings.length))]
    elif settings.type in (LeadType.ARC_CW, LeadType.ARC_CCW):
        direction_sign = 1 if settings.type is LeadType.ARC_CCW else -1
        if settings.radius > 1e-9 and settings.sweep > 1e-9:
            segments = [
                _tangent_arc(
                    point,
                    tangent,
                    direction_sign,
                    settings.radius,
                    settings.sweep,
                    lead_in=False,
                )
            ]
    if not segments:
        return Lead()
    return Lead(segments=segments, pierce_point=None, valid=True)


class CollisionIndex:
    """Bounding-box filtered segment index for lead collision checks."""

    def __init__(self, flatten_tolerance: float) -> None:
        self.flatten_tolerance = flatten_tolerance
        self.entries: list[tuple[str, Point, Point, tuple[float, float, float, float]]] = []

    def add_polyline(
        self, owner: str, points: Sequence[Point], closed: bool = False
    ) -> None:
        if len(points) < 2:
            return
        pairs = list(zip(points, points[1:]))
        if closed and distance(points[0], points[-1]) > 1e-9:
            pairs.append((points[-1], points[0]))
        for p1, p2 in pairs:
            self.entries.append((owner, p1, p2, _segment_bbox(p1, p2)))

    def add_primitives(
        self, owner: str, segments: Sequence[Primitive], closed: bool = False
    ) -> None:
        points = segments_to_polyline(segments, self.flatten_tolerance)
        self.add_polyline(owner, points, closed=closed)

    def add_lead(self, owner: str, lead: Optional[Lead]) -> None:
        if lead is None or not lead.segments:
            return
        self.add_primitives(owner, lead.segments, closed=False)

    def intersects(self, primitives: Sequence[Primitive], exclude_owner: str) -> bool:
        points = segments_to_polyline(primitives, self.flatten_tolerance)
        if len(points) < 2:
            return False
        pairs = list(zip(points, points[1:]))
        for p1, p2 in pairs:
            box = _segment_bbox(p1, p2)
            for owner, q1, q2, qbox in self.entries:
                if owner == exclude_owner:
                    continue
                if not _bbox_overlap(box, qbox):
                    continue
                if segments_intersect(p1, p2, q1, q2):
                    return True
        return False


def _segment_bbox(p1: Point, p2: Point) -> tuple[float, float, float, float]:
    return (
        min(p1.x, p2.x),
        min(p1.y, p2.y),
        max(p1.x, p2.x),
        max(p1.y, p2.y),
    )


def _bbox_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    eps: float = 1e-9,
) -> bool:
    return not (
        a[2] < b[0] - eps
        or b[2] < a[0] - eps
        or a[3] < b[1] - eps
        or b[3] < a[1] - eps
    )


def validate_lead(
    lead: Optional[Lead],
    owner_id: str,
    containment: Containment,
    collision: CollisionIndex,
    flatten_tolerance: float,
) -> list[str]:
    if lead is None or not lead.segments:
        return []
    issues: list[str] = []
    points = segments_to_polyline(lead.segments, flatten_tolerance)
    for point in points:
        if containment.point_in_material(point):
            issues.append("Lead intersects part material")
            break
    if not issues:
        for p1, p2 in zip(points, points[1:]):
            mid = Point((p1.x + p2.x) / 2.0, (p1.y + p2.y) / 2.0)
            if containment.point_in_material(mid):
                issues.append("Lead intersects part material")
                break
    if collision.intersects(lead.segments, exclude_owner=owner_id):
        issues.append("Lead intersects another cut path or lead")
    return issues


def candidate_fractions(cut: ToolpathCut) -> list[tuple[float, float]]:
    """Return ``(fraction, score)`` start candidates ordered by preference."""
    segments = cut.segments
    if not segments:
        return []
    if not cut.closed:
        return [(0.0, 1.0)]
    total = sum(primitive_length(s) for s in segments)
    if total <= 1e-9:
        return []
    candidates: list[tuple[float, float]] = []
    cum = 0.0
    for segment in segments:
        length = primitive_length(segment)
        if length <= 1e-9:
            continue
        if isinstance(segment, Circle):
            top_t = 0.25 if segment.ccw else 0.75
            order = [top_t, 0.0, 0.5, (top_t + 0.5) % 1.0]
            for order_index, t in enumerate(order):
                fraction = (cum + t * length) / total
                score = length * (1.5 if order_index == 0 else 0.7)
                candidates.append((fraction, score))
        else:
            weight = 1.2 if isinstance(segment, Line) else 0.9
            for order_index, t in enumerate((0.5, 0.25, 0.75)):
                fraction = (cum + t * length) / total
                score = length * weight * (1.0 if order_index == 0 else 0.6)
                candidates.append((fraction, score))
        cum += length
    candidates.sort(key=lambda item: (-item[1], item[0]))
    # Deduplicate near-identical fractions while preserving order.
    unique: list[tuple[float, float]] = []
    for fraction, score in candidates:
        if any(abs(fraction - existing) <= 1e-6 for existing, _ in unique):
            continue
        unique.append((fraction, score))
        if len(unique) >= 128:
            break
    return unique


@dataclass
class LeadPlacementResult:
    start_fraction: float
    lead_in: Optional[Lead] = None
    lead_out: Optional[Lead] = None
    warnings: list[str] = field(default_factory=list)


def place_leads(
    cut: ToolpathCut,
    settings: LeadSettings,
    override: Optional[ContourOverride],
    containment: Containment,
    collision: CollisionIndex,
    flatten_tolerance: float,
    scrap_left: bool = True,
    manual_anchor: Optional[float] = None,
    layer_lead_in: Optional[LeadOverride] = None,
    layer_lead_out: Optional[LeadOverride] = None,
) -> LeadPlacementResult:
    override = override or ContourOverride()
    lead_in_settings = effective_lead_in(
        settings, override.lead_in, layer_lead_in
    )
    lead_out_settings = effective_lead_out(
        settings, override.lead_out, layer_lead_out
    )
    warnings: list[str] = []

    if cut.closed:
        manual = manual_anchor if manual_anchor is not None else override.anchor_fraction
        if manual is not None:
            candidates = [(manual % 1.0, 1.0)]
        else:
            candidates = candidate_fractions(cut)
    else:
        candidates = [(0.0, 1.0)]

    need_lead_in = lead_in_settings.enabled and lead_in_settings.type is not LeadType.NONE
    need_lead_out = lead_out_settings.enabled and lead_out_settings.type is not LeadType.NONE
    if not candidates:
        return LeadPlacementResult(0.0)
    if not need_lead_in and not need_lead_out:
        if cut.closed:
            manual = manual_anchor if manual_anchor is not None else override.anchor_fraction
            return LeadPlacementResult((manual or 0.0) % 1.0 if manual is not None else 0.0)
        return LeadPlacementResult(0.0)

    def build_for_fraction(
        fraction: float,
    ) -> tuple[Lead, Lead, list[str]]:
        if cut.closed:
            point, tangent = point_tangent_at_fraction(cut.segments, fraction)
            if need_lead_in:
                lead_in = build_lead_in(point, tangent, lead_in_settings, scrap_left)
            else:
                lead_in = Lead()
            if need_lead_out:
                overburn = None
                if lead_out_settings.type is LeadType.OVERBURN:
                    total = sum(primitive_length(s) for s in cut.segments)
                    length = min(max(0.0, lead_out_settings.overburn_length), total)
                    if length > 1e-9 and total > 1e-9:
                        rotated = rotate_closed_path(cut.segments, fraction)
                        overburn = slice_path(rotated, 0.0, length / total)
                lead_out = build_lead_out(
                    point, tangent, lead_out_settings, scrap_left, overburn_segments=overburn
                )
            else:
                lead_out = Lead()
            issues = []
            issues.extend(
                validate_lead(
                    lead_in if lead_in.segments else None,
                    cut.contour_id,
                    containment,
                    collision,
                    flatten_tolerance,
                )
            )
            issues.extend(
                validate_lead(
                    lead_out if lead_out.segments else None,
                    cut.contour_id,
                    containment,
                    collision,
                    flatten_tolerance,
                )
            )
            return lead_in, lead_out, issues
        # Open cut: lead-in attaches at the start, lead-out at the end.
        start_point = primitive_start(cut.segments[0])
        start_tangent = primitive_tangent_at(cut.segments[0], 0.0)
        end_point = primitive_end(cut.segments[-1])
        end_tangent = primitive_tangent_at(cut.segments[-1], 1.0)
        lead_in = (
            build_lead_in(start_point, start_tangent, lead_in_settings, scrap_left)
            if need_lead_in
            else Lead()
        )
        lead_out = (
            build_lead_out(end_point, end_tangent, lead_out_settings, scrap_left)
            if need_lead_out
            else Lead()
        )
        issues = []
        issues.extend(
            validate_lead(
                lead_in if lead_in.segments else None,
                cut.contour_id,
                containment,
                collision,
                flatten_tolerance,
            )
        )
        issues.extend(
            validate_lead(
                lead_out if lead_out.segments else None,
                cut.contour_id,
                containment,
                collision,
                flatten_tolerance,
            )
        )
        return lead_in, lead_out, issues

    best_candidate: Optional[tuple[float, Lead, Lead, list[str]]] = None
    best_issue_count = 10**9
    for fraction, _score in candidates:
        lead_in, lead_out, issues = build_for_fraction(fraction)
        if not issues:
            result = LeadPlacementResult(fraction, lead_in, lead_out, [])
            return result
        if len(issues) < best_issue_count:
            best_issue_count = len(issues)
            best_candidate = (fraction, lead_in, lead_out, issues)
    if best_candidate is None:
        return LeadPlacementResult(0.0)
    fraction, lead_in, lead_out, issues = best_candidate
    if lead_in.segments:
        lead_in.valid = False
        lead_in.warnings.extend(issues)
    if lead_out.segments:
        lead_out.valid = False
        lead_out.warnings.extend(issues)
    warnings.extend(issues)
    warnings.append("No collision-free lead placement found; least-conflicting position used")
    return LeadPlacementResult(fraction, lead_in, lead_out, warnings)


def place_tab_leads(
    cut: ToolpathCut,
    runs: Sequence[Sequence[Primitive]],
    lead_in_settings: EffectiveLeadIn,
    lead_out_settings: EffectiveLeadOut,
    tab_leads_enabled: bool,
    scrap_left: bool,
    containment: Containment,
    collision: CollisionIndex,
    flatten_tolerance: float,
) -> tuple[list[tuple[Optional[Lead], Optional[Lead]]], list[str]]:
    """Place optional leads on the runs of a tabbed closed contour.

    Run 0 starts at the primary tab break and the final run ends at that same
    break; those edges receive the contour's normal lead-in/lead-out. Other
    tab-break edges receive leads only when ``tab_leads_enabled`` is set.
    """
    result: list[tuple[Optional[Lead], Optional[Lead]]] = []
    warnings: list[str] = []
    if not runs:
        return result, warnings
    last_index = len(runs) - 1
    need_in = (
        lead_in_settings.enabled
        and lead_in_settings.type is not LeadType.NONE
    )
    need_out = (
        lead_out_settings.enabled
        and lead_out_settings.type is not LeadType.NONE
    )

    for index, run in enumerate(runs):
        if not run:
            result.append((None, None))
            continue
        allow_in = index == 0 or tab_leads_enabled
        allow_out = index == last_index or tab_leads_enabled
        lead_in: Optional[Lead] = None
        if allow_in and need_in:
            point = primitive_start(run[0])
            tangent = primitive_tangent_at(run[0], 0.0)
            candidate = build_lead_in(
                point, tangent, lead_in_settings, scrap_left
            )
            if candidate.segments:
                issues = validate_lead(
                    candidate,
                    cut.contour_id,
                    containment,
                    collision,
                    flatten_tolerance,
                )
                if issues:
                    candidate.valid = False
                    candidate.warnings.extend(issues)
                    label = (
                        "Lead-in at primary start"
                        if index == 0
                        else f"Lead-in at tab break {index + 1}"
                    )
                    warnings.append(f"{label}: " + "; ".join(issues))
                lead_in = candidate

        lead_out: Optional[Lead] = None
        if allow_out and need_out:
            point = primitive_end(run[-1])
            tangent = primitive_tangent_at(run[-1], 1.0)
            candidate = build_lead_out(
                point, tangent, lead_out_settings, scrap_left
            )
            if candidate.segments:
                issues = validate_lead(
                    candidate,
                    cut.contour_id,
                    containment,
                    collision,
                    flatten_tolerance,
                )
                if issues:
                    candidate.valid = False
                    candidate.warnings.extend(issues)
                    label = (
                        "Lead-out at primary end"
                        if index == last_index
                        else f"Lead-out at tab break {index + 1}"
                    )
                    warnings.append(f"{label}: " + "; ".join(issues))
                lead_out = candidate

        result.append((lead_in, lead_out))
        collision.add_lead(cut.contour_id, lead_in)
        collision.add_lead(cut.contour_id, lead_out)
    return result, warnings
