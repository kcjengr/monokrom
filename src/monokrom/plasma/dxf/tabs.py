"""Tab/bridge layout along closed contours."""
from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Optional, Sequence

from .geometry import Primitive, rotate_closed_path, slice_path
from .perforate import segments_length


@dataclass
class TabLayout:
    tabs: list[float]
    width: float
    primary_index: int
    start_fraction: float
    runs: list[list[Primitive]] = field(default_factory=list)
    gaps: list[list[Primitive]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _circular_distance(a: float, b: float) -> float:
    delta = abs((a - b) % 1.0)
    return min(delta, 1.0 - delta)


def build_tab_layout(
    segments: Sequence[Primitive],
    tabs: Sequence[float],
    width: float,
    preferred_fraction: Optional[float] = None,
) -> tuple[Optional[TabLayout], list[str]]:
    """Split a closed cut path into uncut tab gaps and cutting runs.

    Tab positions are normalized center fractions along ``segments``. The
    primary gap is chosen from the gap boundaries nearest
    ``preferred_fraction``; run 0 starts after that gap and the final run ends
    before it. Returns ``(None, warnings)`` when no valid layout can be made.
    """
    warnings: list[str] = []
    clean_tabs: list[float] = []
    for value in tabs:
        try:
            fraction = float(value)
        except (TypeError, ValueError):
            continue
        if isfinite(fraction):
            clean_tabs.append(fraction % 1.0)
    clean_tabs.sort()
    if not clean_tabs:
        return None, warnings
    if not segments:
        warnings.append("Tabs ignored: contour has no cut path")
        return None, warnings

    total = segments_length(segments)
    if total <= 1e-9:
        warnings.append("Tabs ignored: contour has zero length")
        return None, warnings
    try:
        width = float(width)
    except (TypeError, ValueError):
        width = 0.0
    if width <= 0.0:
        warnings.append("Tabs ignored: tab width must be greater than zero")
        return None, warnings
    if width >= total:
        warnings.append("Tabs ignored: tab width is larger than the contour")
        return None, warnings
    half_fraction = (width / 2.0) / total
    if half_fraction * 2.0 >= 1.0:
        warnings.append("Tabs ignored: tab width is too large for the contour")
        return None, warnings

    # Drop overlapping tab placements while preserving the first placement.
    non_overlapping: list[float] = []
    separation = 2.0 * half_fraction
    for center in clean_tabs:
        if any(
            _circular_distance(center, existing) <= separation + 1e-9
            for existing in non_overlapping
        ):
            warnings.append(
                "Overlapping tab placement ignored because it is too close "
                "to another tab"
            )
            continue
        non_overlapping.append(center)
    clean_tabs = sorted(non_overlapping)
    if not clean_tabs:
        warnings.append("Tabs ignored: all tab placements overlap")
        return None, warnings

    target = preferred_fraction if preferred_fraction is not None else clean_tabs[0]
    target = float(target) % 1.0
    start_boundaries = [
        (center + half_fraction) % 1.0 for center in clean_tabs
    ]
    primary_index = min(
        range(len(clean_tabs)),
        key=lambda index: (
            _circular_distance(start_boundaries[index], target),
            index,
        ),
    )
    primary_center = clean_tabs[primary_index]
    start_fraction = start_boundaries[primary_index]
    rotated = rotate_closed_path(segments, start_fraction)

    other_centers = sorted(
        (center - start_fraction) % 1.0
        for index, center in enumerate(clean_tabs)
        if index != primary_index
    )
    runs: list[list[Primitive]] = []
    gaps: list[list[Primitive]] = []
    cursor = 0.0
    for center in other_centers:
        gap_start = center - half_fraction
        gap_end = center + half_fraction
        if gap_start > cursor + 1e-12:
            runs.append(slice_path(rotated, cursor, gap_start))
        gaps.append(slice_path(rotated, gap_start, gap_end))
        cursor = gap_end
    primary_gap_start = 1.0 - 2.0 * half_fraction
    if primary_gap_start > cursor + 1e-12:
        runs.append(slice_path(rotated, cursor, primary_gap_start))
    gaps.append(slice_path(rotated, primary_gap_start, 1.0))
    if len(runs) != len(clean_tabs) or any(not run for run in runs):
        warnings.append(
            "Tabs ignored: placement leaves no valid cutting runs"
        )
        return None, warnings

    return (
        TabLayout(
            tabs=clean_tabs,
            width=width,
            primary_index=primary_index,
            start_fraction=start_fraction,
            runs=runs,
            gaps=gaps,
            warnings=warnings,
        ),
        warnings,
    )
