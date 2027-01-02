"""Deterministic cut ordering for DXF toolpaths."""
from __future__ import annotations

from typing import Sequence

from .model import ToolpathCut


def order_cuts(
    cuts: Sequence[ToolpathCut], layer_order: Sequence[str]
) -> list[ToolpathCut]:
    """Order cuts by layer top-to-bottom, then internal/open/external rules.

    Layer order is the primary key. Within a layer, closed internal contours
    (containment depth > 0) are ordered deepest-first, followed by open
    contours, with closed external profiles (depth 0) last. Import order is the
    final tie-breaker. The returned list has ``order_index`` assigned.
    """
    layer_rank = {name: index for index, name in enumerate(layer_order)}

    def key(cut: ToolpathCut):
        rank = layer_rank.get(cut.layer, len(layer_rank))
        if cut.closed:
            if (cut.depth or 0) > 0:
                return (rank, 0, -(cut.depth or 0), cut.contour_index)
            return (rank, 2, 0, cut.contour_index)
        return (rank, 1, 0, cut.contour_index)

    ordered = sorted(cuts, key=key)
    for index, cut in enumerate(ordered):
        cut.order_index = index
    return ordered
