"""Pure helpers for toolpath visual annotations (direction arrows)."""
from __future__ import annotations

from math import hypot
from typing import Sequence

from .geometry import Point, point_tangent_at_fraction, primitive_length, rotate_closed_path
from .model import ToolpathCut


def path_length(segments: Sequence) -> float:
    return sum(primitive_length(segment) for segment in segments)


def arrow_placements(
    cut: ToolpathCut,
    spacing: float,
    max_arrows: int = 8,
) -> list[tuple[Point, Point]]:
    """Return ``(point, tangent)`` placements along the actual cut order.

    Closed paths are rotated so arrows follow the cut from the current start
    anchor. Arrows are placed at the centre of equal segments along the path,
    keeping them away from the start marker and lead-in.
    """
    if not cut.segments:
        return []
    if cut.cut_runs:
        placements: list[tuple[Point, Point]] = []
        for run in cut.cut_runs:
            total = path_length(run)
            if total <= 1e-9:
                continue
            if spacing <= 1e-9:
                count = 1
            else:
                count = max(1, min(max_arrows, int(total / spacing + 0.5)))
            for index in range(count):
                fraction = (index + 0.5) / count
                placements.append(point_tangent_at_fraction(run, fraction))
        return placements
    if cut.closed:
        path = rotate_closed_path(cut.segments, cut.start_fraction)
    else:
        path = list(cut.segments)
    total = path_length(path)
    if total <= 1e-9:
        return []
    if spacing <= 1e-9:
        count = 1
    else:
        count = max(1, min(max_arrows, int(total / spacing + 0.5)))
    placements: list[tuple[Point, Point]] = []
    for index in range(count):
        fraction = (index + 0.5) / count
        placements.append(point_tangent_at_fraction(path, fraction))
    return placements


def arrow_size(kerf_width: float, extent: float) -> float:
    """Return an arrow length in model units proportional to the drawing."""
    return max(
        max(kerf_width, 0.0) * 2.5,
        max(extent, 1.0) * 0.012,
        1e-6,
    )
