"""Deterministic cut ordering for DXF toolpaths."""
from __future__ import annotations

from typing import Sequence

from .model import Role, ToolpathCut


def order_cuts(
    cuts: Sequence[ToolpathCut], layer_order: Sequence[str]
) -> list[ToolpathCut]:
    """Order cuts innermost-first, then layer order, then import order.

    Closed contours are ordered by descending containment depth so holes are
    cut before their enclosing profile. Open chains follow all closed contours
    in layer/import order. The returned list has ``order_index`` assigned.
    """
    layer_rank = {name: index for index, name in enumerate(layer_order)}

    def key(cut: ToolpathCut):
        rank = layer_rank.get(cut.layer, len(layer_rank))
        if cut.closed:
            return (0, -cut.depth, rank, cut.contour_index)
        return (1, rank, cut.contour_index)

    ordered = sorted(cuts, key=key)
    for index, cut in enumerate(ordered):
        cut.order_index = index
    return ordered
