"""Analytic kerf offset for closed line/arc contours."""
from __future__ import annotations

from math import atan2, tau
from typing import Optional, Sequence

from .geometry import (
    Arc,
    Circle,
    Line,
    Point,
    TAU,
    angle_on_arc,
    circle_circle_intersections,
    distance,
    line_circle_intersections,
    line_line_intersection,
    normalize_angle,
    point_in_polygon,
    polyline_signed_area,
    primitive_end,
    primitive_intersections,
    primitive_length,
    primitive_point_at,
    primitive_start,
    primitive_tangent_at,
    reverse_segments,
    segments_area,
    segments_to_polyline,
    signed_angle_between,
    slice_primitive,
    unit,
)
from .model import Role

EPS = 1e-7


def offset_contour(
    segments: Sequence[Primitive],
    role: Role,
    offset_distance: float,
    flatten_tolerance: float = 0.05,
) -> tuple[Optional[list[Primitive]], list[str]]:
    """Offset a closed contour by ``offset_distance`` to its scrap (left) side.

    Open contours and zero offsets are returned unchanged. Returns
    ``(segments, warnings)``; ``segments`` is ``None`` when the contour
    collapses.
    """
    warnings: list[str] = []
    if role is Role.OPEN:
        return list(segments), warnings
    if not segments:
        return None, ["Empty contour"]

    if len(segments) == 1 and isinstance(segments[0], Circle):
        circle = segments[0]
        if offset_distance <= 0.0:
            return [Circle(circle.center, circle.radius, ccw=(role is Role.HOLE))], warnings
        if role is Role.HOLE:
            new_radius = circle.radius - offset_distance
            ccw = True
        else:
            new_radius = circle.radius + offset_distance
            ccw = False
        if new_radius <= EPS:
            return None, ["Contour collapsed after kerf offset"]
        return [Circle(circle.center, new_radius, ccw=ccw)], warnings

    # Normalise orientation so the scrap side is the left of travel.
    desired_ccw = role is Role.HOLE
    area = segments_area(segments, flatten_tolerance)
    if abs(area) <= EPS:
        return None, ["Degenerate contour cannot be offset"]
    is_ccw = area > 0.0
    oriented = list(segments)
    if is_ccw != desired_ccw:
        oriented = reverse_segments(oriented)
    if offset_distance <= 0.0:
        return oriented, warnings

    offsets: list[Primitive] = []
    for segment in oriented:
        shifted = _offset_primitive_left(segment, offset_distance)
        if shifted is None:
            return None, ["Contour collapsed after kerf offset"]
        offsets.append(shifted)

    if len(offsets) == 1:
        return offsets, warnings

    joins: list[Optional[Primitive]] = [None] * len(oriented)
    for i in range(len(oriented)):
        orig_i = oriented[i]
        orig_next = oriented[(i + 1) % len(oriented)]
        off_i = offsets[i]
        off_next = offsets[(i + 1) % len(oriented)]
        joint = primitive_end(orig_i)
        # Use the next primitive's start point when the joint has a tiny
        # chaining tolerance gap; average gives the join centre.
        joint_next = primitive_start(orig_next)
        if distance(joint, joint_next) <= max(EPS, offset_distance * 1e-3):
            joint = Point(
                (joint.x + joint_next.x) / 2.0,
                (joint.y + joint_next.y) / 2.0,
            )
        off_end = primitive_end(off_i)
        off_start = primitive_start(off_next)
        gap = distance(off_end, off_start)
        if gap <= 1e-6:
            joins[i] = None
            continue
        t1 = primitive_tangent_at(orig_i, 1.0)
        t2 = primitive_tangent_at(orig_next, 0.0)
        turn = signed_angle_between(t1, t2)
        if turn < -1e-9:
            # Offsets diverge: round join around the original joint.
            radius = distance(joint, off_end)
            if radius <= EPS:
                joins[i] = Line(off_end, off_start)
                continue
            start_angle = atan2(off_end.y - joint.y, off_end.x - joint.x)
            sweep = signed_angle_between(off_end - joint, off_start - joint)
            if abs(sweep) <= EPS or (sweep > 0) != (turn > 0):
                sweep = turn
            joins[i] = Arc(joint, radius, start_angle, sweep)
        elif turn > 1e-9:
            # Offsets converge: trim both to their nearest intersection.
            candidates = _offset_intersections(off_i, off_next)
            chosen: Optional[Point] = None
            best = float("inf")
            for candidate in candidates:
                dist = distance(candidate, joint)
                if dist < best:
                    best = dist
                    chosen = candidate
            if chosen is None:
                joins[i] = Line(off_end, off_start)
                warnings.append("Corner join fell back to a straight connector")
                continue
            new_i = _trim_end(off_i, chosen)
            new_next = _trim_start(off_next, chosen)
            if new_i is None or new_next is None:
                return None, ["Contour collapsed after kerf offset"]
            offsets[i] = new_i
            offsets[(i + 1) % len(oriented)] = new_next
            joins[i] = None
        else:
            # Nearly tangent or parallel; close any remaining gap directly.
            joins[i] = Line(off_end, off_start)
            if gap > 1e-4 * max(1.0, abs(offset_distance)):
                warnings.append("Tangent join had a non-zero gap")

    assembled: list[Primitive] = []
    for i in range(len(offsets)):
        assembled.append(offsets[i])
        join = joins[i]
        if join is not None and primitive_length(join) > 1e-9:
            assembled.append(join)

    if _has_self_intersection(assembled):
        trimmed, loop_warnings = _trim_self_intersections(
            assembled, desired_ccw, flatten_tolerance
        )
        warnings.extend(loop_warnings)
        if trimmed is None:
            return None, warnings + ["Contour collapsed after kerf offset"]
        return trimmed, warnings

    return assembled, warnings


def _offset_primitive_left(primitive: Primitive, d: float) -> Optional[Primitive]:
    if isinstance(primitive, Line):
        delta = primitive.end - primitive.start
        length = delta.length()
        if length <= EPS:
            return None
        normal = Point(-delta.y / length, delta.x / length) * d
        return Line(primitive.start + normal, primitive.end + normal)
    if isinstance(primitive, Arc):
        if primitive.sweep >= 0.0:
            radius = primitive.radius - d
        else:
            radius = primitive.radius + d
        if radius <= EPS:
            return None
        return Arc(primitive.center, radius, primitive.start_angle, primitive.sweep)
    if primitive.ccw:
        radius = primitive.radius - d
    else:
        radius = primitive.radius + d
    if radius <= EPS:
        return None
    return Circle(primitive.center, radius, primitive.ccw)


def _offset_intersections(p: Primitive, q: Primitive) -> list[Point]:
    if isinstance(p, Line) and isinstance(q, Line):
        point = line_line_intersection(p.start, p.end, q.start, q.end)
        return [point] if point is not None else []
    if isinstance(p, Line) and not isinstance(q, Line):
        return _filter_on_primitive(
            line_circle_intersections(p.start, p.end, q.center, q.radius), p, q
        )
    if not isinstance(p, Line) and isinstance(q, Line):
        return _filter_on_primitive(
            line_circle_intersections(q.start, q.end, p.center, p.radius), p, q
        )
    return _filter_on_primitive(
        circle_circle_intersections(p.center, p.radius, q.center, q.radius), p, q
    )


def _filter_on_primitive(
    points: Sequence[Point], p: Primitive, q: Primitive
) -> list[Point]:
    result: list[Point] = []
    for point in points:
        if not _on_curve(p, point):
            continue
        if not _on_curve(q, point):
            continue
        result.append(point)
    return result


def _on_curve(primitive: Primitive, p: Point, eps: float = 1e-5) -> bool:
    if isinstance(primitive, Line):
        from .geometry import point_on_primitive

        return point_on_primitive(primitive, p, eps)
    if isinstance(primitive, Circle):
        return abs(distance(primitive.center, p) - primitive.radius) <= eps
    angle = atan2(p.y - primitive.center.y, p.x - primitive.center.x)
    if not angle_on_arc(primitive, angle, eps=max(eps / max(primitive.radius, 1e-9), 1e-7)):
        return False
    return abs(distance(primitive.center, p) - primitive.radius) <= eps


def _trim_end(primitive: Primitive, p: Point) -> Optional[Primitive]:
    if isinstance(primitive, Line):
        if distance(primitive.start, p) <= EPS:
            return None
        if distance(primitive.start, p) <= distance(primitive.start, primitive.end) + 1e-5:
            return Line(primitive.start, p)
        # Extend the line to the intersection when needed.
        return Line(primitive.start, p)
    if isinstance(primitive, Arc):
        angle = atan2(p.y - primitive.center.y, p.x - primitive.center.x)
        if primitive.sweep >= 0.0:
            sweep = (angle - primitive.start_angle) % TAU
            if sweep <= 1e-9:
                return None
            if sweep > abs(primitive.sweep) + 1e-5:
                # The intersection lies outside the arc sweep; leave it alone
                # rather than generating a winding arc.
                return primitive
            return Arc(primitive.center, primitive.radius, primitive.start_angle, sweep)
        sweep_mag = (primitive.start_angle - angle) % TAU
        if sweep_mag <= 1e-9:
            return None
        if sweep_mag > abs(primitive.sweep) + 1e-5:
            return primitive
        return Arc(
            primitive.center, primitive.radius, primitive.start_angle, -sweep_mag
        )
    return primitive


def _trim_start(primitive: Primitive, p: Point) -> Optional[Primitive]:
    if isinstance(primitive, Line):
        if distance(primitive.end, p) <= EPS:
            return None
        return Line(p, primitive.end)
    if isinstance(primitive, Arc):
        angle = atan2(p.y - primitive.center.y, p.x - primitive.center.x)
        end_angle = primitive.end_angle
        if primitive.sweep >= 0.0:
            sweep = (end_angle - angle) % TAU
            if sweep <= 1e-9:
                return None
            if sweep > abs(primitive.sweep) + 1e-5:
                return primitive
            return Arc(primitive.center, primitive.radius, angle, sweep)
        sweep_mag = (angle - end_angle) % TAU
        if sweep_mag <= 1e-9:
            return None
        if sweep_mag > abs(primitive.sweep) + 1e-5:
            return primitive
        return Arc(primitive.center, primitive.radius, angle, -sweep_mag)
    return primitive


def _has_self_intersection(segments: Sequence[Primitive]) -> bool:
    count = len(segments)
    if count < 4:
        return False
    for i in range(count):
        for j in range(i + 1, count):
            # Adjacent segments share an endpoint by construction.
            if j == i + 1 or (i == 0 and j == count - 1):
                continue
            if primitive_intersections(segments[i], segments[j]):
                return True
    return False


def _trim_self_intersections(
    segments: Sequence[Primitive],
    desired_ccw: bool,
    tolerance: float,
) -> tuple[Optional[list[Primitive]], list[str]]:
    polyline = segments_to_polyline(segments, tolerance)
    if len(polyline) < 4:
        return None, ["Offset self-intersection could not be resolved"]
    if distance(polyline[0], polyline[-1]) <= 1e-7:
        polyline = polyline[:-1]
    n = len(polyline)
    splits: list[list[tuple[float, Point]]] = [
        [(0.0, polyline[i]), (1.0, polyline[(i + 1) % n])] for i in range(n)
    ]
    for i in range(n):
        a = polyline[i]
        b = polyline[(i + 1) % n]
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            c = polyline[j]
            d = polyline[(j + 1) % n]
            from .geometry import segment_intersection_points

            points = segment_intersection_points(a, b, c, d, eps=1e-7)
            for point in points:
                ti = _param_on_segment(a, b, point)
                tj = _param_on_segment(c, d, point)
                if ti is not None and tj is not None:
                    splits[i].append((ti, point))
                    splits[j].append((tj, point))

    for i in range(n):
        splits[i].sort(key=lambda item: item[0])

    def node_key(p: Point) -> tuple[float, float]:
        return (round(p.x, 6), round(p.y, 6))

    walk: list[tuple[float, float]] = []
    coords: dict[tuple[float, float], Point] = {}
    for i in range(n):
        for _, point in splits[i]:
            key = node_key(point)
            coords.setdefault(key, point)
            if not walk or walk[-1] != key:
                walk.append(key)
    if walk and walk[0] == walk[-1]:
        walk = walk[:-1]
    if len(walk) < 3:
        return None, ["Offset self-intersection could not be resolved"]

    # Decompose the closed walk into simple cycles.
    cycles: list[list[tuple[float, float]]] = []
    stack: list[tuple[float, float]] = []
    positions: dict[tuple[float, float], int] = {}
    for key in walk:
        if key in positions:
            idx = positions[key]
            cycle = stack[idx:]
            if len(cycle) >= 3:
                cycles.append(list(cycle))
            for node in stack[idx + 1:]:
                positions.pop(node, None)
            stack = stack[:idx + 1]
        else:
            positions[key] = len(stack)
            stack.append(key)
    if len(stack) >= 3:
        cycles.append(list(stack))

    if not cycles:
        return None, ["Offset self-intersection could not be resolved"]

    scored: list[tuple[bool, float, list[tuple[float, float]]]] = []
    for cycle in cycles:
        points = [coords[key] for key in cycle]
        area = polyline_signed_area(points)
        matches = (area > 0.0) == desired_ccw
        scored.append((matches, abs(area), cycle))
    valid = [item for item in scored if item[0] and item[1] > 1e-9]
    if not valid:
        valid = sorted(scored, key=lambda item: item[1], reverse=True)[:1]
        if valid:
            matches, area, _ = valid[0]
            if not matches:
                return None, ["Offset contour collapsed or became invalid"]
    if not valid:
        return None, ["Offset self-intersection could not be resolved"]
    _, _, best_cycle = max(valid, key=lambda item: item[1])
    points = [coords[key] for key in best_cycle]
    result: list[Primitive] = []
    for i, p1 in enumerate(points):
        p2 = points[(i + 1) % len(points)]
        if distance(p1, p2) > 1e-9:
            result.append(Line(p1, p2))
    if not result:
        return None, ["Offset self-intersection could not be resolved"]
    return result, ["Self-intersecting offset was trimmed to its largest valid loop"]


def _param_on_segment(a: Point, b: Point, p: Point) -> Optional[float]:
    delta = b - a
    length_sq = delta.x * delta.x + delta.y * delta.y
    if length_sq <= EPS:
        return 0.0
    t = ((p.x - a.x) * delta.x + (p.y - a.y) * delta.y) / length_sq
    if -1e-7 <= t <= 1.0 + 1e-7:
        return max(0.0, min(1.0, t))
    return None
