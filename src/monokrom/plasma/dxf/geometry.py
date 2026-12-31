"""Analytic 2D geometry helpers for the DXF import pipeline.

The module is deliberately free of Qt and of any CAM state so it can be used
both by the import pipeline and by headless unit tests.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import (
    atan2,
    ceil,
    cos,
    hypot,
    pi,
    sin,
    sqrt,
)
from typing import Iterable, Optional, Sequence, Union

TAU = 2.0 * pi
GEOM_EPS = 1e-7


@dataclass(frozen=True)
class Point:
    x: float
    y: float

    def __add__(self, other: "Point") -> "Point":
        return Point(self.x + other.x, self.y + other.y)

    def __sub__(self, other: "Point") -> "Point":
        return Point(self.x - other.x, self.y - other.y)

    def __mul__(self, factor: float) -> "Point":
        return Point(self.x * factor, self.y * factor)

    def __rmul__(self, factor: float) -> "Point":
        return self * factor

    def __truediv__(self, factor: float) -> "Point":
        return Point(self.x / factor, self.y / factor)

    def length(self) -> float:
        return hypot(self.x, self.y)


@dataclass(frozen=True)
class Line:
    start: Point
    end: Point


@dataclass(frozen=True)
class Arc:
    center: Point
    radius: float
    start_angle: float
    sweep: float  # signed: positive is counter-clockwise

    @property
    def end_angle(self) -> float:
        return self.start_angle + self.sweep


@dataclass(frozen=True)
class Circle:
    center: Point
    radius: float
    ccw: bool = True


Primitive = Union[Line, Arc, Circle]


# -- Basic vector helpers ---------------------------------------------------

def point(x: float, y: float) -> Point:
    return Point(float(x), float(y))


def distance(a: Point, b: Point) -> float:
    return hypot(b.x - a.x, b.y - a.y)


def dot(a: Point, b: Point) -> float:
    return a.x * b.x + a.y * b.y


def cross(a: Point, b: Point) -> float:
    return a.x * b.y - a.y * b.x


def unit(vector: Point) -> Point:
    length = vector.length()
    if length <= GEOM_EPS:
        return Point(0.0, 0.0)
    return vector / length


def polar(center: Point, radius: float, angle: float) -> Point:
    return Point(
        center.x + radius * cos(angle),
        center.y + radius * sin(angle),
    )


def rotate_vector(vector: Point, angle: float) -> Point:
    c = cos(angle)
    s = sin(angle)
    return Point(vector.x * c - vector.y * s, vector.x * s + vector.y * c)


def normalize_angle(angle: float) -> float:
    """Return ``angle`` in the range [0, 2*pi)."""
    return angle % TAU


def signed_angle_between(a: Point, b: Point) -> float:
    """Return the signed angle from vector ``a`` to vector ``b`` in (-pi, pi]."""
    return atan2(cross(a, b), dot(a, b))


# -- Primitive inspection ---------------------------------------------------

def arc_start_point(arc: Arc) -> Point:
    return polar(arc.center, arc.radius, arc.start_angle)


def arc_end_point(arc: Arc) -> Point:
    return polar(arc.center, arc.radius, arc.end_angle)


def circle_start_point(circle: Circle) -> Point:
    return polar(circle.center, circle.radius, 0.0)


def primitive_start(primitive: Primitive) -> Point:
    if isinstance(primitive, Line):
        return primitive.start
    if isinstance(primitive, Arc):
        return arc_start_point(primitive)
    return circle_start_point(primitive)


def primitive_end(primitive: Primitive) -> Point:
    if isinstance(primitive, Line):
        return primitive.end
    if isinstance(primitive, Arc):
        return arc_end_point(primitive)
    return circle_start_point(primitive)


def primitive_length(primitive: Primitive) -> float:
    if isinstance(primitive, Line):
        return distance(primitive.start, primitive.end)
    if isinstance(primitive, Arc):
        return abs(primitive.sweep) * primitive.radius
    return TAU * primitive.radius


def primitive_point_at(primitive: Primitive, t: float) -> Point:
    """Return the point at normalised parameter ``t`` in [0, 1]."""
    if isinstance(primitive, Line):
        delta = primitive.end - primitive.start
        return primitive.start + delta * t
    if isinstance(primitive, Arc):
        angle = primitive.start_angle + primitive.sweep * t
        return polar(primitive.center, primitive.radius, angle)
    direction = 1.0 if primitive.ccw else -1.0
    angle = direction * TAU * t
    return polar(primitive.center, primitive.radius, angle)


def primitive_tangent_at(primitive: Primitive, t: float) -> Point:
    """Return the unit tangent vector in the direction of travel at ``t``."""
    if isinstance(primitive, Line):
        return unit(primitive.end - primitive.start)
    if isinstance(primitive, Arc):
        angle = primitive.start_angle + primitive.sweep * t
        if primitive.sweep >= 0.0:
            return Point(-sin(angle), cos(angle))
        return Point(sin(angle), -cos(angle))
    angle = (1.0 if primitive.ccw else -1.0) * TAU * t
    if primitive.ccw:
        return Point(-sin(angle), cos(angle))
    return Point(sin(angle), -cos(angle))


def reverse_primitive(primitive: Primitive) -> Primitive:
    if isinstance(primitive, Line):
        return Line(primitive.end, primitive.start)
    if isinstance(primitive, Arc):
        return Arc(
            primitive.center,
            primitive.radius,
            primitive.end_angle,
            -primitive.sweep,
        )
    return Circle(primitive.center, primitive.radius, not primitive.ccw)


def reverse_segments(segments: Iterable[Primitive]) -> list[Primitive]:
    return [reverse_primitive(segment) for segment in reversed(list(segments))]


# -- Angle and arc containment ----------------------------------------------

def angle_on_arc(arc: Arc, angle: float, eps: float = 1e-9) -> bool:
    if abs(arc.sweep) >= TAU - eps:
        return True
    if arc.sweep >= 0.0:
        delta = (angle - arc.start_angle) % TAU
        return delta <= arc.sweep + eps or abs(delta - TAU) <= eps
    delta = (arc.start_angle - angle) % TAU
    return delta <= abs(arc.sweep) + eps or abs(delta - TAU) <= eps


def point_on_primitive(primitive: Primitive, p: Point, eps: float = 1e-6) -> bool:
    if isinstance(primitive, Line):
        if distance(primitive.start, primitive.end) <= GEOM_EPS:
            return distance(primitive.start, p) <= eps
        length = distance(primitive.start, primitive.end)
        if abs(cross(primitive.end - primitive.start, p - primitive.start)) > eps * length:
            return False
        return (
            min(primitive.start.x, primitive.end.x) - eps
            <= p.x
            <= max(primitive.start.x, primitive.end.x) + eps
            and min(primitive.start.y, primitive.end.y) - eps
            <= p.y
            <= max(primitive.start.y, primitive.end.y) + eps
        )
    center = primitive.center
    radius = primitive.radius
    if abs(distance(center, p) - radius) > eps:
        return False
    if isinstance(primitive, Circle):
        return True
    angle = atan2(p.y - center.y, p.x - center.x)
    return angle_on_arc(primitive, angle, eps=max(eps / max(radius, 1e-9), 1e-9))


# -- Flattening and polygons ------------------------------------------------

def _arc_steps(radius: float, sweep: float, tolerance: float) -> int:
    if tolerance <= 0.0 or radius <= tolerance:
        return max(2, int(ceil(abs(sweep) / (pi / 12.0))))
    ratio = max(-1.0, min(1.0, 1.0 - tolerance / radius))
    max_angle = 2.0 * _acos(ratio)
    if max_angle <= 1e-6:
        return max(2, int(ceil(abs(sweep) / (pi / 36.0))))
    return max(1, int(ceil(abs(sweep) / max_angle)))


def _acos(value: float) -> float:
    # Local wrapper keeps the import list small and clamps for float noise.
    from math import acos

    return acos(max(-1.0, min(1.0, value)))


def flatten_primitive(primitive: Primitive, tolerance: float = 0.05) -> list[Point]:
    """Return a polyline approximation including the start and end points."""
    if isinstance(primitive, Line):
        return [primitive.start, primitive.end]
    if isinstance(primitive, Arc):
        steps = _arc_steps(primitive.radius, primitive.sweep, tolerance)
        return [
            primitive_point_at(primitive, i / steps)
            for i in range(steps + 1)
        ]
    direction = 1.0 if primitive.ccw else -1.0
    sweep = direction * TAU
    steps = _arc_steps(primitive.radius, sweep, tolerance)
    return [
        polar(primitive.center, primitive.radius, direction * TAU * i / steps)
        for i in range(steps + 1)
    ]


def segments_to_polyline(
    segments: Sequence[Primitive], tolerance: float = 0.05
) -> list[Point]:
    points: list[Point] = []
    for segment in segments:
        part = flatten_primitive(segment, tolerance)
        for p in part:
            if not points or distance(points[-1], p) > 1e-9:
                points.append(p)
    return points


def polyline_signed_area(points: Sequence[Point]) -> float:
    if len(points) < 3:
        return 0.0
    area = 0.0
    for i, p in enumerate(points):
        q = points[(i + 1) % len(points)]
        area += p.x * q.y - q.x * p.y
    return area / 2.0


def segments_area(segments: Sequence[Primitive], tolerance: float = 0.05) -> float:
    return polyline_signed_area(segments_to_polyline(segments, tolerance))


def polyline_is_ccw(points: Sequence[Point]) -> bool:
    return polyline_signed_area(points) > 0.0


def point_in_polygon(points: Sequence[Point], p: Point) -> bool:
    """Ray-casting point-in-polygon. Points on the boundary are unspecified."""
    if len(points) < 3:
        return False
    inside = False
    j = len(points) - 1
    for i in range(len(points)):
        a = points[i]
        b = points[j]
        if ((a.y > p.y) != (b.y > p.y)):
            x_intersect = (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x
            if p.x < x_intersect:
                inside = not inside
        j = i
    return inside


# -- Intersections ----------------------------------------------------------

def _orientation(a: Point, b: Point, c: Point) -> float:
    return cross(b - a, c - a)


def _point_on_segment(a: Point, b: Point, p: Point, eps: float = 1e-9) -> bool:
    if abs(_orientation(a, b, p)) > eps * max(1.0, distance(a, b)):
        return False
    return (
        min(a.x, b.x) - eps <= p.x <= max(a.x, b.x) + eps
        and min(a.y, b.y) - eps <= p.y <= max(a.y, b.y) + eps
    )


def segments_intersect(
    a: Point, b: Point, c: Point, d: Point, eps: float = 1e-9
) -> bool:
    o1 = _orientation(a, b, c)
    o2 = _orientation(a, b, d)
    o3 = _orientation(c, d, a)
    o4 = _orientation(c, d, b)
    if ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps)) and (
        (o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps)
    ):
        return True
    if abs(o1) <= eps and _point_on_segment(a, b, c, eps):
        return True
    if abs(o2) <= eps and _point_on_segment(a, b, d, eps):
        return True
    if abs(o3) <= eps and _point_on_segment(c, d, a, eps):
        return True
    if abs(o4) <= eps and _point_on_segment(c, d, b, eps):
        return True
    return False


def line_line_intersection(
    a: Point, b: Point, c: Point, d: Point
) -> Optional[Point]:
    """Intersection of two infinite lines, or None when parallel."""
    r = b - a
    s = d - c
    denom = cross(r, s)
    if abs(denom) <= GEOM_EPS:
        return None
    t = cross(c - a, s) / denom
    return a + r * t


def segment_intersection_points(
    a: Point, b: Point, c: Point, d: Point, eps: float = 1e-9
) -> list[Point]:
    r = b - a
    s = d - c
    denom = cross(r, s)
    if abs(denom) > eps:
        t = cross(c - a, s) / denom
        u = cross(c - a, r) / denom
        if -eps <= t <= 1.0 + eps and -eps <= u <= 1.0 + eps:
            return [a + r * t]
        return []
    if abs(cross(c - a, r)) > eps:
        return []
    points: list[Point] = []
    for p in (a, b, c, d):
        if _point_on_segment(a, b, p, eps) and _point_on_segment(c, d, p, eps):
            if not any(distance(p, q) <= eps for q in points):
                points.append(p)
    return points


def line_circle_intersections(
    a: Point, b: Point, center: Point, radius: float
) -> list[Point]:
    """Intersections of the infinite line through a-b with a circle."""
    direction = b - a
    length_sq = dot(direction, direction)
    if length_sq <= GEOM_EPS:
        return []
    f = a - center
    b_dot = 2.0 * dot(f, direction)
    c_val = dot(f, f) - radius * radius
    disc = b_dot * b_dot - 4.0 * length_sq * c_val
    if disc < -GEOM_EPS:
        return []
    disc = max(0.0, disc)
    sqrt_disc = sqrt(disc)
    t1 = (-b_dot - sqrt_disc) / (2.0 * length_sq)
    t2 = (-b_dot + sqrt_disc) / (2.0 * length_sq)
    p1 = a + direction * t1
    if abs(t2 - t1) <= GEOM_EPS:
        return [p1]
    return [p1, a + direction * t2]


def circle_circle_intersections(
    c1: Point, r1: float, c2: Point, r2: float
) -> list[Point]:
    d = distance(c1, c2)
    if d <= GEOM_EPS:
        return []
    if d > r1 + r2 + GEOM_EPS or d < abs(r1 - r2) - GEOM_EPS:
        return []
    a = (r1 * r1 - r2 * r2 + d * d) / (2.0 * d)
    h_sq = r1 * r1 - a * a
    if h_sq < -GEOM_EPS:
        return []
    h = sqrt(max(0.0, h_sq))
    base = c1 + (c2 - c1) * (a / d)
    offset = Point(-(c2.y - c1.y) * h / d, (c2.x - c1.x) * h / d)
    if h <= GEOM_EPS:
        return [base]
    return [base + offset, base - offset]


def primitive_intersections(p: Primitive, q: Primitive) -> list[Point]:
    """Return isolated intersection points between two primitives.

    Overlapping collinear lines or coincident circles are not treated as a set
    of intersection points; callers use bounding/overlap tests for those cases.
    """
    if isinstance(p, Line) and isinstance(q, Line):
        if line_line_intersection(p.start, p.end, q.start, q.end) is None:
            return []
        return segment_intersection_points(p.start, p.end, q.start, q.end)
    if isinstance(p, Line) and not isinstance(q, Line):
        points = line_circle_intersections(p.start, p.end, q.center, q.radius)
        return [
            pt for pt in points
            if point_on_primitive(p, pt) and point_on_primitive(q, pt, eps=1e-6)
        ]
    if not isinstance(p, Line) and isinstance(q, Line):
        return primitive_intersections(q, p)
    points = circle_circle_intersections(p.center, p.radius, q.center, q.radius)
    return [
        pt for pt in points
        if point_on_primitive(p, pt, eps=1e-6)
        and point_on_primitive(q, pt, eps=1e-6)
    ]


# -- Bounding boxes ---------------------------------------------------------

def primitive_bbox(primitive: Primitive, eps: float = 1e-9) -> tuple[float, float, float, float]:
    if isinstance(primitive, Line):
        return (
            min(primitive.start.x, primitive.end.x),
            min(primitive.start.y, primitive.end.y),
            max(primitive.start.x, primitive.end.x),
            max(primitive.start.y, primitive.end.y),
        )
    points = [primitive_start(primitive), primitive_end(primitive)]
    if isinstance(primitive, Circle):
        center = primitive.center
        radius = primitive.radius
        return (
            center.x - radius,
            center.y - radius,
            center.x + radius,
            center.y + radius,
        )
    for angle in (0.0, pi / 2.0, pi, 3.0 * pi / 2.0):
        if angle_on_arc(primitive, angle, eps):
            points.append(polar(primitive.center, primitive.radius, angle))
    xs = [p.x for p in points]
    ys = [p.y for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def bbox_union(
    boxes: Iterable[tuple[float, float, float, float]]
) -> tuple[float, float, float, float]:
    it = iter(boxes)
    try:
        min_x, min_y, max_x, max_y = next(it)
    except StopIteration:
        return (0.0, 0.0, 0.0, 0.0)
    for x0, y0, x1, y1 in it:
        min_x = min(min_x, x0)
        min_y = min(min_y, y0)
        max_x = max(max_x, x1)
        max_y = max(max_y, y1)
    return min_x, min_y, max_x, max_y


def segments_bbox(segments: Sequence[Primitive]) -> tuple[float, float, float, float]:
    return bbox_union(primitive_bbox(s) for s in segments)


# -- Projection, path parameters, slicing -----------------------------------

def nearest_point_on_primitive(primitive: Primitive, p: Point) -> tuple[Point, float]:
    if isinstance(primitive, Line):
        delta = primitive.end - primitive.start
        length_sq = dot(delta, delta)
        if length_sq <= GEOM_EPS:
            return primitive.start, 0.0
        t = max(0.0, min(1.0, dot(p - primitive.start, delta) / length_sq))
        return primitive.start + delta * t, t
    center = primitive.center
    if isinstance(primitive, Circle):
        angle = atan2(p.y - center.y, p.x - center.x)
        direction = 1.0 if primitive.ccw else -1.0
        rel = (direction * angle) % TAU
        t = rel / TAU
        return polar(center, primitive.radius, direction * TAU * t), t
    angle = atan2(p.y - center.y, p.x - center.x)
    if primitive.sweep >= 0.0:
        delta = (angle - primitive.start_angle) % TAU
        if delta <= primitive.sweep:
            t = delta / primitive.sweep if primitive.sweep > GEOM_EPS else 0.0
        elif delta - primitive.sweep < TAU - delta:
            t = 1.0
        else:
            t = 0.0
    else:
        delta = (primitive.start_angle - angle) % TAU
        sweep = abs(primitive.sweep)
        if delta <= sweep:
            t = delta / sweep if sweep > GEOM_EPS else 0.0
        elif delta - sweep < TAU - delta:
            t = 1.0
        else:
            t = 0.0
    return primitive_point_at(primitive, t), t


def nearest_point_on_path(
    segments: Sequence[Primitive], p: Point
) -> tuple[float, Point]:
    """Return ``(fraction, point)`` where fraction is normalised path length."""
    if not segments:
        return 0.0, p
    total = sum(primitive_length(s) for s in segments)
    if total <= GEOM_EPS:
        return 0.0, primitive_start(segments[0])
    best_dist = float("inf")
    best_fraction = 0.0
    best_point = primitive_start(segments[0])
    cum = 0.0
    for segment in segments:
        length = primitive_length(segment)
        point_on, t = nearest_point_on_primitive(segment, p)
        dist = distance(point_on, p)
        if dist < best_dist:
            best_dist = dist
            best_fraction = (cum + t * length) / total
            best_point = point_on
        cum += length
    return best_fraction, best_point


def point_tangent_at_fraction(
    segments: Sequence[Primitive], fraction: float
) -> tuple[Point, Point]:
    if not segments:
        return Point(0.0, 0.0), Point(1.0, 0.0)
    fraction = max(0.0, min(1.0, fraction))
    total = sum(primitive_length(s) for s in segments)
    if total <= GEOM_EPS:
        return primitive_start(segments[0]), primitive_tangent_at(segments[0], 0.0)
    target = fraction * total
    cum = 0.0
    for index, segment in enumerate(segments):
        length = primitive_length(segment)
        if target <= cum + length + 1e-12 or index == len(segments) - 1:
            local = 0.0 if length <= GEOM_EPS else (target - cum) / length
            local = max(0.0, min(1.0, local))
            return (
                primitive_point_at(segment, local),
                primitive_tangent_at(segment, local),
            )
        cum += length
    return primitive_end(segments[-1]), primitive_tangent_at(segments[-1], 1.0)


def slice_primitive(primitive: Primitive, t0: float, t1: float) -> Optional[Primitive]:
    t0 = max(0.0, min(1.0, t0))
    t1 = max(0.0, min(1.0, t1))
    if t1 - t0 <= 1e-12:
        return None
    if isinstance(primitive, Line):
        if abs(t1 - t0 - 1.0) <= 1e-12:
            return primitive
        return Line(primitive_point_at(primitive, t0), primitive_point_at(primitive, t1))
    if isinstance(primitive, Arc):
        start_angle = primitive.start_angle + primitive.sweep * t0
        sweep = primitive.sweep * (t1 - t0)
        if abs(sweep) >= TAU - 1e-12:
            return Circle(primitive.center, primitive.radius, ccw=sweep > 0)
        return Arc(primitive.center, primitive.radius, start_angle, sweep)
    direction = 1.0 if primitive.ccw else -1.0
    sweep = direction * TAU * (t1 - t0)
    if abs(sweep) >= TAU - 1e-12:
        return Circle(primitive.center, primitive.radius, primitive.ccw)
    return Arc(
        primitive.center,
        primitive.radius,
        direction * TAU * t0,
        sweep,
    )


def slice_path(
    segments: Sequence[Primitive],
    start_fraction: float = 0.0,
    end_fraction: float = 1.0,
) -> list[Primitive]:
    """Slice a path between two normalised arc-length fractions (no wrap)."""
    if not segments:
        return []
    start_fraction = max(0.0, min(1.0, start_fraction))
    end_fraction = max(0.0, min(1.0, end_fraction))
    if end_fraction - start_fraction <= 1e-12:
        return []
    total = sum(primitive_length(s) for s in segments)
    if total <= GEOM_EPS:
        return []
    target_start = start_fraction * total
    target_end = end_fraction * total
    result: list[Primitive] = []
    cum = 0.0
    for segment in segments:
        length = primitive_length(segment)
        seg_start = cum
        seg_end = cum + length
        if length > GEOM_EPS and seg_end > target_start + 1e-12 and seg_start < target_end - 1e-12:
            local_start = max(0.0, (target_start - seg_start) / length)
            local_end = min(1.0, (target_end - seg_start) / length)
            piece = slice_primitive(segment, local_start, local_end)
            if piece is not None:
                result.append(piece)
        cum = seg_end
    return result


def rotate_closed_path(
    segments: Sequence[Primitive], start_fraction: float
) -> list[Primitive]:
    """Return a closed path reordered to start at ``start_fraction``."""
    if not segments:
        return []
    if start_fraction <= 1e-12:
        return list(segments)
    start_fraction = start_fraction % 1.0
    if start_fraction <= 1e-12:
        return list(segments)
    total = sum(primitive_length(s) for s in segments)
    if total <= GEOM_EPS:
        return list(segments)
    target = start_fraction * total
    cum = 0.0
    for index, segment in enumerate(segments):
        length = primitive_length(segment)
        if length > GEOM_EPS and target <= cum + length + 1e-12:
            local = max(0.0, min(1.0, (target - cum) / length))
            if local <= 1e-12:
                return list(segments[index:]) + list(segments[:index])
            if local >= 1.0 - 1e-12:
                next_index = (index + 1) % len(segments)
                return list(segments[next_index:]) + list(segments[:next_index])
            tail = slice_primitive(segment, local, 1.0)
            head = slice_primitive(segment, 0.0, local)
            result: list[Primitive] = []
            if tail is not None:
                result.append(tail)
            result.extend(segments[index + 1:])
            result.extend(segments[:index])
            if head is not None:
                result.append(head)
            return result
        cum += length
    return list(segments)


def angular_length_on_primitive(primitive: Primitive, start_fraction: float, length: float) -> float:
    """Helper to convert a physical length into a path fraction."""
    total = sum(primitive_length(s) for s in (primitive,))
    if total <= GEOM_EPS:
        return 0.0
    return min(1.0, max(0.0, length / total))
