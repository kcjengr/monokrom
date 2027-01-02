"""Perforation layout calculations for open contours."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Sequence

from .geometry import Primitive, primitive_length, slice_path
from .model import PerforatePlacement


@dataclass
class PerforationLayout:
    length: float
    cut_size: float
    count: int
    gap: float
    placement: PerforatePlacement
    runs: list[tuple[float, float]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    count_changed: bool = False
    parity_adjusted: bool = False


def _gap_for_count(
    length: float, cut_size: float, count: int, placement: PerforatePlacement
) -> Optional[float]:
    if count < 1 or cut_size <= 0.0 or length <= 0.0:
        return None
    if count * cut_size >= length:
        return None
    if placement is PerforatePlacement.CENTER:
        if count % 2 == 0:
            return None
        return (length - count * cut_size) / (count + 1)
    if count == 1:
        return (length - cut_size) / 2.0
    return (length - count * cut_size) / (count - 1)


def _max_valid_count(
    length: float, cut_size: float, placement: PerforatePlacement
) -> int:
    if cut_size <= 0.0 or length <= 0.0 or cut_size >= length:
        return 0
    # Need count * cut_size < length (strictly, so a positive gap exists).
    max_count = int((length - 1e-9) / cut_size)
    if placement is PerforatePlacement.CENTER:
        if max_count % 2 == 0:
            max_count -= 1
    return max(0, max_count)


def _runs_for_layout(
    length: float,
    cut_size: float,
    count: int,
    gap: float,
    placement: PerforatePlacement,
) -> list[tuple[float, float]]:
    if count <= 0:
        return []
    if placement is PerforatePlacement.CENTER or count == 1:
        if count == 1 and placement is PerforatePlacement.ENDS:
            start = (length - cut_size) / 2.0
            return [(start / length, (start + cut_size) / length)]
        starts = [
            gap + index * (cut_size + gap) for index in range(count)
        ]
    else:
        starts = [index * (cut_size + gap) for index in range(count)]
    return [
        (start / length, (start + cut_size) / length) for start in starts
    ]


def default_cut_count(
    length: float,
    cut_size: float,
    placement: PerforatePlacement = PerforatePlacement.CENTER,
) -> int:
    """Choose the valid count whose gap is closest to ``cut_size``."""
    if length <= 0.0 or cut_size <= 0.0 or cut_size >= length:
        return 0
    max_count = _max_valid_count(length, cut_size, placement)
    if max_count < 1:
        return 0
    if placement is PerforatePlacement.CENTER:
        candidates = range(1, max_count + 1, 2)
    else:
        candidates = range(1, max_count + 1)
    best_count = 0
    best_score = None
    for count in candidates:
        gap = _gap_for_count(length, cut_size, count, placement)
        if gap is None or gap <= 0.0:
            continue
        score = abs(gap - cut_size)
        if best_score is None or score < best_score - 1e-9:
            best_score = score
            best_count = count
    return best_count


def calculate_layout(
    length: float,
    cut_size: float,
    count: int,
    placement: PerforatePlacement = PerforatePlacement.CENTER,
) -> PerforationLayout:
    warnings: list[str] = []
    original_count = int(count)
    count = max(0, int(count))
    cut_size = max(0.0, float(cut_size))

    if length <= 0.0 or cut_size <= 0.0 or cut_size >= length:
        warnings.append(
            "Perforation disabled: cut size does not fit within the contour length"
        )
        return PerforationLayout(
            length=length,
            cut_size=cut_size,
            count=0,
            gap=0.0,
            placement=placement,
            runs=[],
            warnings=warnings,
            count_changed=count != original_count or original_count != 0,
        )

    parity_adjusted = False
    if placement is PerforatePlacement.CENTER and count > 0 and count % 2 == 0:
        candidates = [count - 1, count + 1]
        valid = []
        for candidate in candidates:
            gap = _gap_for_count(length, cut_size, candidate, placement)
            if gap is not None and gap > 0.0:
                valid.append((abs(gap - cut_size), candidate))
        if valid:
            valid.sort(key=lambda item: (item[0], item[1]))
            count = valid[0][1]
            parity_adjusted = True

    gap = _gap_for_count(length, cut_size, count, placement)
    if gap is None or gap <= 0.0:
        max_count = _max_valid_count(length, cut_size, placement)
        if max_count <= 0:
            warnings.append(
                "Perforation disabled: no valid cut count fits the contour length"
            )
            return PerforationLayout(
                length=length,
                cut_size=cut_size,
                count=0,
                gap=0.0,
                placement=placement,
                runs=[],
                warnings=warnings,
                count_changed=count != original_count,
                parity_adjusted=parity_adjusted,
            )
        if count != max_count:
            warnings.append(
                f"Perforation count adjusted from {count} to {max_count} to fit the contour"
            )
        count = max_count
        gap = _gap_for_count(length, cut_size, count, placement)
        if gap is None:
            return PerforationLayout(
                length=length,
                cut_size=cut_size,
                count=0,
                gap=0.0,
                placement=placement,
                runs=[],
                warnings=warnings,
                count_changed=True,
                parity_adjusted=parity_adjusted,
            )

    runs = _runs_for_layout(length, cut_size, count, gap, placement)
    return PerforationLayout(
        length=length,
        cut_size=cut_size,
        count=count,
        gap=gap,
        placement=placement,
        runs=runs,
        warnings=warnings,
        count_changed=count != original_count,
        parity_adjusted=parity_adjusted,
    )


def perforate_segments(
    segments: Sequence[Primitive], layout: PerforationLayout
) -> list[list[Primitive]]:
    """Return one segment list per perforation cut run."""
    runs: list[list[Primitive]] = []
    for start_fraction, end_fraction in layout.runs:
        part = slice_path(segments, start_fraction, end_fraction)
        if part:
            runs.append(part)
    return runs


def perforation_gaps(
    segments: Sequence[Primitive], layout: PerforationLayout
) -> list[list[Primitive]]:
    """Return segment lists for the uncut gaps between perforation runs."""
    gaps: list[list[Primitive]] = []
    cursor = 0.0
    for start_fraction, end_fraction in layout.runs:
        if start_fraction > cursor + 1e-12:
            part = slice_path(segments, cursor, start_fraction)
            if part:
                gaps.append(part)
        cursor = max(cursor, end_fraction)
    if cursor < 1.0 - 1e-12:
        part = slice_path(segments, cursor, 1.0)
        if part:
            gaps.append(part)
    return gaps


def segments_length(segments: Sequence[Primitive]) -> float:
    return sum(primitive_length(segment) for segment in segments)
