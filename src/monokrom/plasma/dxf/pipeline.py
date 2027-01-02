"""Build an ordered, offset, lead-annotated toolpath from a DXF model."""
from __future__ import annotations

from typing import Optional, Sequence

from .geometry import (
    point_in_polygon,
    primitive_end,
    primitive_point_at,
    primitive_start,
    reverse_segments,
    segments_intersect,
)
from .leads import (
    CollisionIndex,
    candidate_fractions,
    effective_lead_in,
    effective_lead_out,
    place_leads,
    place_tab_leads,
)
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
    default_cut_count,
    perforate_segments,
    perforation_gaps,
    segments_length,
)
from .tabs import build_tab_layout
from .topology import build_containment


def _open_inside_polygon(
    segments, polygon
) -> bool:
    """Return True when an open contour is fully enclosed by *polygon*."""
    if not segments or not polygon:
        return False
    edge_count = len(polygon)
    for segment in segments:
        for t in (0.0, 0.5, 1.0):
            if not point_in_polygon(polygon, primitive_point_at(segment, t)):
                return False
        start = primitive_start(segment)
        end = primitive_end(segment)
        for index in range(edge_count):
            a = polygon[index]
            b = polygon[(index + 1) % edge_count]
            if segments_intersect(start, end, a, b):
                return False
    return True


def _layer_order_conflict_warnings(
    ordered_cuts: list[ToolpathCut],
    containment,
    contours_by_id: dict[str, Contour],
    layer_rank: dict[str, int],
) -> list[DxfWarning]:
    """Warn when an enclosing cut is scheduled before a contained cut."""
    warnings: list[DxfWarning] = []
    cuts_by_id = {cut.contour_id: cut for cut in ordered_cuts}
    pairs: dict[tuple[str, str], dict] = {}

    def record(enclosing: ToolpathCut, enclosed: ToolpathCut) -> None:
        enclosing_rank = layer_rank.get(
            enclosing.layer, len(layer_rank)
        )
        enclosed_rank = layer_rank.get(enclosed.layer, len(layer_rank))
        if enclosing_rank >= enclosed_rank:
            return
        key = (enclosing.layer, enclosed.layer)
        entry = pairs.setdefault(
            key, {"enclosing_id": enclosing.contour_id, "cuts": set()}
        )
        entry["cuts"].add(enclosed.contour_id)

    # Closed descendants in the containment tree.
    for cut in ordered_cuts:
        if not cut.closed or (cut.depth or 0) <= 0:
            continue
        parent = containment.parents.get(cut.contour_id)
        seen = {cut.contour_id}
        while parent is not None and parent not in seen:
            seen.add(parent)
            enclosing = cuts_by_id.get(parent)
            if enclosing is not None:
                record(enclosing, cut)
            parent = containment.parents.get(parent)

    # Open contours fully enclosed by a closed contour polygon.
    for cut in ordered_cuts:
        if cut.closed:
            continue
        contour = contours_by_id.get(cut.contour_id)
        if contour is None:
            continue
        for enclosing in ordered_cuts:
            if not enclosing.closed:
                continue
            polygon = containment.polygons.get(enclosing.contour_id)
            if not polygon:
                continue
            if _open_inside_polygon(contour.segments, polygon):
                record(enclosing, cut)

    for (outer_layer, inner_layer), entry in pairs.items():
        count = len(entry["cuts"])
        noun = "cut" if count == 1 else "cuts"
        message = (
            f"Layer order conflict: layer '{outer_layer}' is above "
            f"'{inner_layer}', but cuts on '{outer_layer}' enclose {count} "
            f"{noun} on '{inner_layer}'. The enclosing cut runs first and "
            "may release the part before internal cuts complete. Move "
            f"'{inner_layer}' above '{outer_layer}' or change the layer "
            "assignment."
        )
        warnings.append(
            DxfWarning(
                "layer_order_containment",
                message,
                layer=outer_layer,
                contour_id=entry["enclosing_id"],
            )
        )
    return warnings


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
    layer_order: Optional[Sequence[str]] = None,
) -> Toolpath:
    """Classify, offset, order, and place leads for all cut contours."""
    overrides = overrides or {}
    layer_names = (
        list(layer_order)
        if layer_order is not None
        else [layer.name for layer in model.layers]
    )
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
        run_leads = None
        cut_style = CutStyle.NORMAL
        tab_fractions: list[float] = []
        tab_width = 0.0
        tab_primary = 0
        cut_start_fraction = 0.0
        perforate_count = 0
        perforate_gap = 0.0
        contour_cut_style = override.cut_style if override is not None else None
        layer_cut_style = (
            layer_info.defaults.cut_style if layer_info is not None else None
        )
        if contour_cut_style is not None:
            effective_style_override = contour_cut_style
            count_is_explicit = True
        elif layer_cut_style is not None:
            effective_style_override = layer_cut_style
            count_is_explicit = False
        else:
            effective_style_override = None
            count_is_explicit = False
        if (
            effective_style_override is not None
            and effective_style_override.style is CutStyle.PERFORATE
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
                perf_settings = effective_style_override.perforate
                if count_is_explicit:
                    requested_count = perf_settings.cut_count
                else:
                    requested_count = default_cut_count(
                        length, perf_settings.cut_size, perf_settings.placement
                    )
                layout = calculate_layout(
                    length,
                    perf_settings.cut_size,
                    requested_count,
                    perf_settings.placement,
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

        requested_tabs = list(override.tabs) if override is not None else []
        if requested_tabs:
            if not contour.closed:
                warnings.append(
                    DxfWarning(
                        "tabs_open_contour",
                        "Tabs apply only to closed contours; ignored",
                        layer=contour.layer,
                        contour_id=contour.id,
                    )
                )
            else:
                preferred = None
                if override is not None and override.anchor_fraction is not None:
                    preferred = override.anchor_fraction
                else:
                    temp_cut = ToolpathCut(
                        contour_id=contour.id,
                        layer=contour.layer,
                        segments=offset_segments,
                        role=role,
                        closed=True,
                    )
                    candidates = candidate_fractions(temp_cut)
                    if candidates:
                        preferred = candidates[0][0]
                tab_layout, tab_warnings = build_tab_layout(
                    offset_segments,
                    requested_tabs,
                    settings.tab_width,
                    preferred_fraction=preferred,
                )
                for message in tab_warnings:
                    warnings.append(
                        DxfWarning(
                            "tabs",
                            message,
                            layer=contour.layer,
                            contour_id=contour.id,
                        )
                    )
                if tab_layout is not None:
                    cut_runs = tab_layout.runs
                    cut_gaps = tab_layout.gaps
                    cut_style = CutStyle.TABS
                    tab_fractions = tab_layout.tabs
                    tab_width = tab_layout.width
                    tab_primary = tab_layout.primary_index
                    cut_start_fraction = tab_layout.start_fraction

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
            run_leads=run_leads,
            tabs=tab_fractions,
            tab_width=tab_width,
            tab_primary=tab_primary,
            start_fraction=cut_start_fraction,
            perforate_count=perforate_count,
            perforate_gap=perforate_gap,
        )
        scrap_left_by_id[contour.id] = scrap_left
        cuts.append(cut)

    ordered = order_cuts(cuts, layer_names)
    layer_rank = {name: index for index, name in enumerate(layer_names)}
    contours_by_id = {contour.id: contour for contour in contours}
    warnings.extend(
        _layer_order_conflict_warnings(
            ordered, containment, contours_by_id, layer_rank
        )
    )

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
            layer_info = layers_by_name.get(cut.layer)
            layer_defaults = (
                layer_info.defaults if layer_info is not None else None
            )
            if cut.cut_style is CutStyle.TABS and cut.cut_runs:
                lead_in_settings = effective_lead_in(
                    settings.lead_settings,
                    override.lead_in if override is not None else None,
                    layer_defaults.lead_in
                    if layer_defaults is not None
                    else None,
                )
                lead_out_settings = effective_lead_out(
                    settings.lead_settings,
                    override.lead_out if override is not None else None,
                    layer_defaults.lead_out
                    if layer_defaults is not None
                    else None,
                )
                run_leads, lead_warnings = place_tab_leads(
                    cut,
                    cut.cut_runs,
                    lead_in_settings,
                    lead_out_settings,
                    bool(override is not None and override.tab_leads),
                    scrap_left_by_id.get(cut.contour_id, True),
                    containment,
                    collision,
                    settings.collision_flatten_tolerance,
                )
                cut.run_leads = run_leads
                cut.lead_in = None
                cut.lead_out = None
                for message in lead_warnings:
                    cut.warnings.append(message)
                    warnings.append(
                        DxfWarning(
                            "lead",
                            message,
                            layer=cut.layer,
                            contour_id=cut.contour_id,
                        )
                    )
                continue
            result = place_leads(
                cut,
                settings.lead_settings,
                override,
                containment,
                collision,
                settings.collision_flatten_tolerance,
                scrap_left=scrap_left_by_id.get(cut.contour_id, True),
                layer_lead_in=(
                    layer_defaults.lead_in if layer_defaults is not None else None
                ),
                layer_lead_out=(
                    layer_defaults.lead_out if layer_defaults is not None else None
                ),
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
