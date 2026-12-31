"""Containment tree, inside/outside classification, and material tests."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Sequence

from .geometry import (
    Point,
    distance,
    point_in_polygon,
    polyline_signed_area,
    primitive_point_at,
    segments_bbox,
    segments_to_polyline,
)
from .model import Contour, ContourOverride, DxfWarning, Role


@dataclass
class Containment:
    polygons: dict[str, list[Point]] = field(default_factory=dict)
    parents: dict[str, Optional[str]] = field(default_factory=dict)
    depths: dict[str, Optional[int]] = field(default_factory=dict)
    roles: dict[str, Role] = field(default_factory=dict)
    areas: dict[str, float] = field(default_factory=dict)

    def point_in_material(self, p: Point) -> bool:
        count = 0
        for polygon in self.polygons.values():
            if point_in_polygon(polygon, p):
                count += 1
        return count % 2 == 1

    def point_in_contour(self, contour_id: str, p: Point) -> bool:
        polygon = self.polygons.get(contour_id)
        return bool(polygon and point_in_polygon(polygon, p))


def closed_polygon(segments, tolerance: float) -> list[Point]:
    points = segments_to_polyline(segments, tolerance)
    if len(points) > 1 and distance(points[0], points[-1]) <= 1e-7:
        points = points[:-1]
    return points


def _bbox_contains(
    outer: tuple[float, float, float, float],
    inner: tuple[float, float, float, float],
    eps: float = 1e-7,
) -> bool:
    return (
        outer[0] <= inner[0] + eps
        and outer[1] <= inner[1] + eps
        and outer[2] >= inner[2] - eps
        and outer[3] >= inner[3] - eps
    )


def build_containment(
    contours: Sequence[Contour],
    flatten_tolerance: float,
    overrides: Optional[dict[str, ContourOverride]] = None,
) -> tuple[Containment, list[DxfWarning]]:
    """Compute roles and containment depths for cut contours.

    Mutates ``contour.role`` and ``contour.depth``. Manual role overrides from
    ``overrides`` are honoured for offset direction and reporting, although the
    containment tree itself is derived from geometry.
    """
    overrides = overrides or {}
    info = Containment()
    warnings: list[DxfWarning] = []

    closed = [c for c in contours if c.closed]
    for contour in contours:
        if not contour.closed:
            contour.role = Role.OPEN
            contour.depth = None
            info.roles[contour.id] = Role.OPEN
            info.depths[contour.id] = None
            continue
        polygon = closed_polygon(contour.segments, flatten_tolerance)
        info.polygons[contour.id] = polygon
        area = polyline_signed_area(polygon)
        info.areas[contour.id] = area
        if abs(area) <= 1e-9:
            warnings.append(
                DxfWarning(
                    "degenerate_contour",
                    "Closed contour has zero area",
                    layer=contour.layer,
                    contour_id=contour.id,
                    handles=contour.source_handles,
                )
            )

    bboxes = {
        contour.id: segments_bbox(contour.segments)
        for contour in closed
    }
    probe_points = {
        contour.id: primitive_point_at(contour.segments[0], 0.5)
        for contour in closed
        if contour.segments
    }

    for contour in closed:
        probe = probe_points.get(contour.id)
        if probe is None:
            info.parents[contour.id] = None
            continue
        best_parent: Optional[str] = None
        best_area = float("inf")
        for candidate in closed:
            if candidate.id == contour.id:
                continue
            if not _bbox_contains(bboxes[candidate.id], bboxes[contour.id]):
                continue
            polygon = info.polygons.get(candidate.id)
            if not polygon:
                continue
            if not point_in_polygon(polygon, probe):
                continue
            area = abs(info.areas.get(candidate.id, 0.0))
            if area < best_area:
                best_area = area
                best_parent = candidate.id
        info.parents[contour.id] = best_parent

    for contour in closed:
        depth = 0
        parent = info.parents.get(contour.id)
        seen = {contour.id}
        while parent is not None:
            if parent in seen:
                warnings.append(
                    DxfWarning(
                        "containment_cycle",
                        "Containment cycle detected; contour treated as outer",
                        layer=contour.layer,
                        contour_id=contour.id,
                    )
                )
                parent = None
                break
            seen.add(parent)
            depth += 1
            parent = info.parents.get(parent)
        contour.depth = depth
        role = Role.OUTER if depth % 2 == 0 else Role.HOLE
        override = overrides.get(contour.id)
        if override is not None and override.role in (Role.OUTER, Role.HOLE):
            role = override.role
        contour.role = role
        info.depths[contour.id] = depth
        info.roles[contour.id] = role

    return info, warnings


def parts(
    contours: Sequence[Contour],
    containment: Containment,
) -> list[list[Contour]]:
    """Return groups of outermost closed contours and their descendants."""
    by_id = {contour.id: contour for contour in contours if contour.closed}
    children: dict[str, list[Contour]] = {cid: [] for cid in by_id}
    roots: list[Contour] = []
    for contour in by_id.values():
        parent = containment.parents.get(contour.id)
        if parent is None or parent not in by_id:
            roots.append(contour)
        else:
            children[parent].append(contour)
    groups: list[list[Contour]] = []

    def collect(contour: Contour) -> list[Contour]:
        group = [contour]
        for child in children.get(contour.id, []):
            group.extend(collect(child))
        return group

    for root in roots:
        groups.append(collect(root))
    return groups
