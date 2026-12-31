"""Endpoint chaining of DXF primitives into closed and open contours."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from .geometry import (
    Circle,
    Line,
    Point,
    Primitive,
    distance,
    primitive_end,
    primitive_length,
    primitive_start,
    reverse_primitive,
)

CHAIN_EPS = 1e-9


@dataclass
class InputSegment:
    primitive: Primitive
    handle: str = ""


@dataclass
class ChainedPiece:
    segments: list[Primitive]
    closed: bool
    handles: tuple[str, ...] = ()
    warnings: list[str] = field(default_factory=list)
    source_index: int = 0


def _cell_key(p: Point, cell: float) -> tuple[int, int]:
    return int(round(p.x / cell)), int(round(p.y / cell))


class _EndpointIndex:
    def __init__(self, tolerance: float) -> None:
        self.tolerance = max(tolerance, CHAIN_EPS)
        self.cell = max(self.tolerance, 1e-6) * 2.0
        self._grid: dict[tuple[int, int], list[tuple[int, int]]] = {}

    def add(self, segment_index: int, end: int, p: Point) -> None:
        self._grid.setdefault(_cell_key(p, self.cell), []).append((segment_index, end))

    def query(self, p: Point) -> list[tuple[int, int]]:
        cx, cy = _cell_key(p, self.cell)
        results: list[tuple[int, int]] = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                results.extend(self._grid.get((cx + dx, cy + dy), ()))
        return results


def _candidates(
    p: Point,
    index: _EndpointIndex,
    segments: Sequence[Primitive],
    used: Sequence[bool],
    tolerance: float,
) -> list[tuple[float, int, int]]:
    found: list[tuple[float, int, int]] = []
    for seg_idx, end in index.query(p):
        if used[seg_idx]:
            continue
        endpoint = (
            primitive_start(segments[seg_idx])
            if end == 0
            else primitive_end(segments[seg_idx])
        )
        dist = distance(p, endpoint)
        if dist <= tolerance:
            found.append((dist, seg_idx, end))
    found.sort(key=lambda item: (item[0], item[1], item[2]))
    return found


def chain_segments(
    items: Sequence[InputSegment], tolerance: float
) -> tuple[list[ChainedPiece], list[str]]:
    """Chain primitives on one layer.

    Each returned chain is ordered head-to-tail. Closed chains are connected
    end-to-start; a gap within ``tolerance`` is closed with a straight segment.
    Ambiguous junctions stop extension and produce a warning instead of guessing.
    """
    tolerance = max(float(tolerance), CHAIN_EPS)
    segments: list[Primitive] = []
    handles: list[str] = []
    source_indices: list[int] = []
    for source_index, item in enumerate(items):
        if primitive_length(item.primitive) <= CHAIN_EPS:
            continue
        segments.append(item.primitive)
        handles.append(item.handle)
        source_indices.append(source_index)

    warnings: list[str] = []
    index = _EndpointIndex(tolerance)
    for i, segment in enumerate(segments):
        if isinstance(segment, Circle):
            continue
        index.add(i, 0, primitive_start(segment))
        index.add(i, 1, primitive_end(segment))

    used = [isinstance(segment, Circle) for segment in segments]
    pieces: list[ChainedPiece] = []

    for i, segment in enumerate(segments):
        if isinstance(segment, Circle):
            pieces.append(
                ChainedPiece(
                    [segment],
                    True,
                    (handles[i],) if handles[i] else (),
                    source_index=source_indices[i],
                )
            )

    for start_idx, start_segment in enumerate(segments):
        if used[start_idx]:
            continue
        used[start_idx] = True
        chain_segments = [start_segment]
        chain_handles = [handles[start_idx]] if handles[start_idx] else []
        chain_warnings: list[str] = []
        chain_source = source_indices[start_idx]

        # Extend forward from the chain tail.
        while True:
            tail = primitive_end(chain_segments[-1])
            candidates = _candidates(tail, index, segments, used, tolerance)
            if not candidates:
                break
            if len(candidates) > 1:
                chain_warnings.append("Ambiguous chaining junction; chain was split")
                break
            _, seg_idx, end = candidates[0]
            used[seg_idx] = True
            segment = segments[seg_idx]
            oriented = segment if end == 0 else reverse_primitive(segment)
            chain_segments.append(oriented)
            if handles[seg_idx] and handles[seg_idx] not in chain_handles:
                chain_handles.append(handles[seg_idx])
            chain_source = min(chain_source, source_indices[seg_idx])

        # Extend backward from the chain head.
        while True:
            head = primitive_start(chain_segments[0])
            candidates = _candidates(head, index, segments, used, tolerance)
            if not candidates:
                break
            if len(candidates) > 1:
                chain_warnings.append("Ambiguous chaining junction; chain was split")
                break
            _, seg_idx, end = candidates[0]
            used[seg_idx] = True
            segment = segments[seg_idx]
            oriented = segment if end == 1 else reverse_primitive(segment)
            chain_segments.insert(0, oriented)
            if handles[seg_idx] and handles[seg_idx] not in chain_handles:
                chain_handles.insert(0, handles[seg_idx])
            chain_source = min(chain_source, source_indices[seg_idx])

        closed = False
        if len(chain_segments) == 1 and isinstance(chain_segments[0], Circle):
            closed = True
        else:
            first = primitive_start(chain_segments[0])
            last = primitive_end(chain_segments[-1])
            gap = distance(first, last)
            if gap <= tolerance:
                closed = True
                if gap > CHAIN_EPS:
                    chain_segments.append(Line(last, first))

        pieces.append(
            ChainedPiece(
                segments=chain_segments,
                closed=closed,
                handles=tuple(chain_handles),
                warnings=chain_warnings,
                source_index=chain_source,
            )
        )

    warnings.extend(w for piece in pieces for w in piece.warnings)
    pieces.sort(key=lambda piece: piece.source_index)
    return pieces, warnings
