"""Build an ordered, offset, lead-annotated toolpath from a DXF model."""
from __future__ import annotations

from typing import Optional

from .geometry import reverse_segments
from .leads import CollisionIndex, place_leads
from .model import (
    Contour,
    ContourOverride,
    CutStyle,
    DxfModel,
    DxfWarning,
    GenerationSettings,
    LeadSettings,
    Operation,
    ProcessSnapshot,
    Role,
    Toolpath,
    ToolpathCut,
)
from .offset import offset_contour
from .order import order_cuts
from .perforate import (
    calculate_layout,
    perforate_segments,
    perforation_gaps,
    segments_length,
)
from .topology import build_containment


def _selected_contours(
    model: DxfModel, overrides: dict[str, ContourOverride]
) -> list[Contour]:
    selected: list[Contour] = []
    for contour in model.contours:
        override = overrides.get(contour.id)
        if override is not None:
            if override.ignored:
                continue
            operation = (
                override.operation
                if override.operation is not None
                else contour.operation
            )
        else:
            operation = contour.operation
        if operation is Operation.CUT:
            selected.append(contour)
    return selected


def build_toolpath(
    model: DxfModel,
    process: ProcessSnapshot,
    settings: GenerationSettings,
    overrides: Optional[dict[str, ContourOverride]] = None,
    leads_enabled: bool = True,
) -> Toolpath:
    """Classify, offset, order, and place leads for all cut contours."""
    overrides = overrides or {}
    warnings: list[DxfWarning] = []
    contours = _selected_contours(model, overrides)
    containment, topology_warnings = build_containment(
        contours, settings.flatten_tolerance, overrides=overrides
    )
    warnings.extend(topology_warnings)

    cuts: list[ToolpathCut] = []
    scrap_left_by_id: dict[str, bool] = {}
    kerf_half = max(0.0, process.kerf) / 2.0

    layers_by_name = {layer.name: layer for layer in model.layers}

    for contour in contours:
        contour.skipped = False
        override = overrides.get(contour.id)
        role = contour.role
        layer_info = layers_by_name.get(contour.layer)
        no_kerf = bool(layer_info and layer_info.no_kerf_compensation)
        contour_kerf_half = 0.0 if no_kerf else kerf_half
        if contour.closed:
            if role is Role.OPEN:
                role = Role.HOLE if (contour.depth or 0) % 2 else Role.OUTER
            offset_segments, offset_warnings = offset_contour(
                contour.segments,
                role,
                contour_kerf_half,
                settings.flatten_tolerance,
            )
            if offset_segments is None:
                contour.skipped = True
                warnings.append(
                    DxfWarning(
                        "offset_collapsed",
                        "; ".join(offset_warnings) or "Contour collapsed after kerf offset",
                        layer=contour.layer,
                        contour_id=contour.id,
                        handles=contour.source_handles,
                    )
                )
                continue
            for message in offset_warnings:
                warnings.append(
                    DxfWarning(
                        "offset",
                        message,
                        layer=contour.layer,
                        contour_id=contour.id,
                        handles=contour.source_handles,
                    )
                )
            scrap_left = True
            if override is not None and override.reversed:
                offset_segments = reverse_segments(offset_segments)
                scrap_left = False
        else:
            offset_segments = list(contour.segments)
            if override is not None and override.reversed:
                offset_segments = reverse_segments(offset_segments)
            scrap_left = True

        cut_runs = None
        cut_gaps = None
        cut_style = CutStyle.NORMAL
        perforate_count = 0
        perforate_gap = 0.0
        cut_override = override.cut_style if override is not None else None
        if (
            cut_override is not None
            and cut_override.style is CutStyle.PERFORATE
        ):
            if contour.closed:
                warnings.append(
                    DxfWarning(
                        "perforation_closed",
                        "Perforation applies only to open contours; using normal cut",
                        layer=contour.layer,
                        contour_id=contour.id,
                    )
                )
            else:
                length = segments_length(offset_segments)
                layout = calculate_layout(
                    length,
                    cut_override.perforate.cut_size,
                    cut_override.perforate.cut_count,
                    cut_override.perforate.placement,
                )
                for message in layout.warnings:
                    warnings.append(
                        DxfWarning(
                            "perforation",
                            message,
                            layer=contour.layer,
                            contour_id=contour.id,
                        )
                    )
                if layout.count <= 0:
                    contour.skipped = True
                    continue
                cut_runs = perforate_segments(offset_segments, layout)
                if not cut_runs:
                    contour.skipped = True
                    continue
                cut_gaps = perforation_gaps(offset_segments, layout)
                cut_style = CutStyle.PERFORATE
                perforate_count = layout.count
                perforate_gap = layout.gap

        cut = ToolpathCut(
            contour_id=contour.id,
            layer=contour.layer,
            segments=offset_segments,
            role=role,
            closed=contour.closed,
            depth=contour.depth or 0,
            contour_index=contour.index,
            kerf_compensated=not no_kerf,
            cut_style=cut_style,
            cut_runs=cut_runs,
            cut_gaps=cut_gaps,
            perforate_count=perforate_count,
            perforate_gap=perforate_gap,
        )
        scrap_left_by_id[contour.id] = scrap_left
        cuts.append(cut)

    ordered = order_cuts(cuts, [layer.name for layer in model.layers])

    if leads_enabled and ordered:
        collision = CollisionIndex(settings.collision_flatten_tolerance)
        for cut in ordered:
            if cut.cut_runs:
                for run in cut.cut_runs:
                    collision.add_primitives(cut.contour_id, run, closed=False)
            else:
                collision.add_primitives(cut.contour_id, cut.segments, closed=cut.closed)

        for cut in ordered:
            if cut.cut_style is CutStyle.PERFORATE:
                cut.lead_in = None
                cut.lead_out = None
                continue
            override = overrides.get(cut.contour_id)
            result = place_leads(
                cut,
                settings.lead_settings,
                override,
                containment,
                collision,
                settings.collision_flatten_tolerance,
                scrap_left=scrap_left_by_id.get(cut.contour_id, True),
            )
            cut.start_fraction = result.start_fraction
            cut.lead_in = result.lead_in if result.lead_in and result.lead_in.segments else None
            cut.lead_out = result.lead_out if result.lead_out and result.lead_out.segments else None
            for message in result.warnings:
                cut.warnings.append(message)
                warnings.append(
                    DxfWarning(
                        "lead",
                        message,
                        layer=cut.layer,
                        contour_id=cut.contour_id,
                    )
                )
            collision.add_lead(cut.contour_id, cut.lead_in)
            collision.add_lead(cut.contour_id, cut.lead_out)

    return Toolpath(cuts=ordered, warnings=warnings)
