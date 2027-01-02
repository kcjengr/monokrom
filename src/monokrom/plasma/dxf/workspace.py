"""Qt-free state controller for the DXF workspace."""
from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Optional

from .gcode import emit_gcode
from .importer import import_dxf
from .model import (
    Contour,
    ContourOverride,
    CutStyle,
    CutStyleOverride,
    DxfModel,
    DxfWarning,
    ImportResult,
    LeadOverride,
    LeadSettings,
    LayerDefaults,
    Operation,
    PerforatePlacement,
    PerforateSettings,
    Placement,
    ProcessSnapshot,
    Role,
    Toolpath,
)
from .pipeline import build_toolpath
from .perforate import (
    calculate_layout,
    default_cut_count,
    segments_length,
)
from .placement import (
    cut_bbox,
    origin_marker_point,
    placement_translation,
    translate_toolpath,
)
from .presets import Presets, load_presets, save_presets
from .project import (
    SidecarData,
    load_sidecar,
    save_sidecar,
)
from .serialize import lead_settings_to_dict, parse_operation
from .settings import (
    DEFAULT_CHAIN_MM,
    DEFAULT_FLATTEN_MM,
    default_generation_settings,
    machine_unit_mm,
)

UNDO_LIMIT = 50


class DxfWorkspaceState:
    """Owns the imported model, overrides, settings, and generated toolpath."""

    def __init__(self, presets_path: Optional[Path] = None) -> None:
        self.model: Optional[DxfModel] = None
        self.source_path: Optional[str] = None
        self.process = ProcessSnapshot(metric=True, kerf=0.0)
        self.settings = default_generation_settings(True)
        self.layer_order: list[str] = []
        self.layer_ops: dict[str, Operation] = {}
        self.layer_no_kerf: dict[str, bool] = {}
        self.layer_defaults: dict[str, LayerDefaults] = {}
        self.overrides: dict[str, ContourOverride] = {}
        self.placement = Placement()
        self.placement_bbox = None
        self.placement_offset = (0.0, 0.0)
        self.origin_marker = None
        self.perforation_layouts = {}
        self.sidecar_data = SidecarData()
        self.toolpath = Toolpath()
        self.warnings: list[DxfWarning] = []
        self.ui_warnings: list[DxfWarning] = []
        self.sidecar_warnings: list[str] = []
        self.sidecar_error: Optional[str] = None
        self.selected_contour_id: Optional[str] = None
        self.selected_contour_ids: list[str] = []
        self.presets_path = presets_path
        self.presets = Presets()
        self._undo_stack: list[tuple] = []
        self._redo_stack: list[tuple] = []
        presets, preset_warnings, error = load_presets(presets_path)
        self.presets = presets
        self._preset_warnings = preset_warnings
        if error:
            self.sidecar_warnings.append(error)

    # -- Loading --------------------------------------------------------------

    def load_file(
        self,
        path: str,
        metric: bool,
        source_units: Optional[str] = None,
        process: Optional[ProcessSnapshot] = None,
    ) -> ImportResult:
        unit = machine_unit_mm(metric)
        result = import_dxf(
            path,
            machine_metric=metric,
            source_units=source_units,
            flatten_tolerance=DEFAULT_FLATTEN_MM / unit,
            chaining_tolerance=DEFAULT_CHAIN_MM / unit,
        )
        if result.requires_units or result.error or result.model is None:
            return result

        model = result.model
        self.model = model
        self.source_path = str(path)
        self.settings = default_generation_settings(metric)
        if self.process is None or process is not None:
            self.process = process if process is not None else ProcessSnapshot(
                metric=metric, kerf=0.0
            )
        else:
            self.process = ProcessSnapshot(
                metric=metric,
                kerf=self.process.kerf,
                process_name=self.process.process_name,
                material_code=self.process.material_code,
                pierce_height=self.process.pierce_height,
                pierce_delay=self.process.pierce_delay,
                cut_height=self.process.cut_height,
                feed_rate=self.process.feed_rate,
                thickness=self.process.thickness,
                thc_on=self.process.thc_on,
                cut_amps=self.process.cut_amps,
                cut_volts=self.process.cut_volts,
                pause_at_end=self.process.pause_at_end,
            )

        self._undo_stack.clear()
        self._redo_stack.clear()
        self.selected_contour_id = None
        self.selected_contour_ids = []
        self.sidecar_warnings = list(self._preset_warnings)
        self.sidecar_error = None
        self.ui_warnings = []

        self.layer_order = [layer.name for layer in model.layers]
        self.layer_ops = {layer.name: layer.operation for layer in model.layers}
        self.layer_no_kerf = {
            layer.name: layer.no_kerf_compensation for layer in model.layers
        }
        self.layer_defaults = {
            layer.name: copy.deepcopy(layer.defaults) for layer in model.layers
        }
        if self.presets.lead_settings is not None:
            self.settings.lead_settings = copy.deepcopy(self.presets.lead_settings)
        if self.presets.tab_width is not None:
            self.settings.tab_width = max(
                0.0, float(self.presets.tab_width)
            )

        sidecar, warnings, error = load_sidecar(str(path))
        self.sidecar_warnings.extend(warnings)
        if error:
            self.sidecar_warnings.append(error)
        self.sidecar_data = sidecar
        self.placement = copy.deepcopy(sidecar.placement)
        if sidecar.layer_order:
            known_names = [layer.name for layer in model.layers]
            ordered = [
                name
                for name in sidecar.layer_order
                if name in known_names
            ]
            ordered.extend(
                name for name in known_names if name not in ordered
            )
            self.layer_order = ordered

        if sidecar.lead_settings is not None:
            self.settings.lead_settings = sidecar.lead_settings
        if sidecar.tab_width is not None:
            self.settings.tab_width = max(0.0, float(sidecar.tab_width))
        for layer in model.layers:
            preset_op = self.presets.operation_for(layer.name)
            if preset_op is not None:
                self.layer_ops[layer.name] = preset_op
            if layer.name in self.presets.layer_no_kerf:
                self.layer_no_kerf[layer.name] = bool(
                    self.presets.layer_no_kerf[layer.name]
                )
            if layer.name in self.presets.layer_defaults:
                self.layer_defaults[layer.name] = copy.deepcopy(
                    self.presets.layer_defaults[layer.name]
                )
            raw = sidecar.layer_operations.get(layer.name)
            if raw is not None:
                parsed = parse_operation(raw)
                if parsed is not None:
                    self.layer_ops[layer.name] = parsed
                else:
                    self.sidecar_warnings.append(
                        f"Unknown layer operation for '{layer.name}': {raw}"
                    )
            if layer.name in sidecar.layer_no_kerf:
                self.layer_no_kerf[layer.name] = bool(
                    sidecar.layer_no_kerf[layer.name]
                )
            if layer.name in sidecar.layer_defaults:
                self.layer_defaults[layer.name] = copy.deepcopy(
                    sidecar.layer_defaults[layer.name]
                )

        known_ids = {contour.id for contour in model.contours}
        self.overrides = {}
        for contour_id, override in sidecar.contours.items():
            if contour_id in known_ids:
                self.overrides[contour_id] = override
            else:
                self.sidecar_warnings.append(
                    f"Orphaned sidecar override for contour {contour_id} was dropped"
                )

        self.regenerate()
        return ImportResult(
            model=model,
            warnings=list(model.warnings) + list(self.sidecar_warnings),
        )

    # -- Derived state -------------------------------------------------------

    @property
    def metric(self) -> bool:
        return bool(self.model.machine_metric) if self.model else self.process.metric

    def contour(self, contour_id: Optional[str]) -> Optional[Contour]:
        if self.model is None or contour_id is None:
            return None
        for contour in self.model.contours:
            if contour.id == contour_id:
                return contour
        return None

    def current_override(self, contour_id: str) -> ContourOverride:
        return self.overrides.get(contour_id, ContourOverride())

    def effective_layer_operation(self, layer_name: str) -> Operation:
        return self.layer_ops.get(layer_name, Operation.CUT)

    def layer_names_in_order(self) -> list[str]:
        if self.model is None:
            return []
        known = [layer.name for layer in self.model.layers]
        ordered = [name for name in self.layer_order if name in known]
        ordered.extend(name for name in known if name not in ordered)
        return ordered

    def ordered_layers(self):
        if self.model is None:
            return []
        by_name = {layer.name: layer for layer in self.model.layers}
        return [
            by_name[name]
            for name in self.layer_names_in_order()
            if name in by_name
        ]

    def all_warnings(self) -> list[DxfWarning]:
        result = list(self.warnings) + list(self.ui_warnings)
        if self.model is not None:
            result = list(self.model.warnings) + result
        for message in self.sidecar_warnings:
            result.append(DxfWarning("sidecar", message))
        return result

    def undo_available(self) -> bool:
        return bool(self._undo_stack)

    def redo_available(self) -> bool:
        return bool(self._redo_stack)

    # -- Undo / persistence ---------------------------------------------------

    def _snapshot(self):
        return (
            copy.deepcopy(self.layer_order),
            copy.deepcopy(self.layer_ops),
            copy.deepcopy(self.layer_no_kerf),
            copy.deepcopy(self.layer_defaults),
            copy.deepcopy(self.overrides),
            copy.deepcopy(self.settings),
            copy.deepcopy(self.placement),
        )

    def _push_undo(self) -> None:
        if self.model is None:
            return
        self._undo_stack.append(self._snapshot())
        if len(self._undo_stack) > UNDO_LIMIT:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def _restore(self, snapshot) -> None:
        (
            self.layer_order,
            self.layer_ops,
            self.layer_no_kerf,
            self.layer_defaults,
            self.overrides,
            self.settings,
            self.placement,
        ) = snapshot
        self.regenerate()
        self._persist()
        self._save_presets()

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        self._redo_stack.append(self._snapshot())
        self._restore(self._undo_stack.pop())
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        self._undo_stack.append(self._snapshot())
        self._restore(self._redo_stack.pop())
        return True

    def _persist(self) -> Optional[str]:
        if self.model is None or self.source_path is None:
            return None
        data = SidecarData(
            source=self.model.source_path,
            units=self.model.source_units,
            kerf_width=self.process.kerf,
            layer_order=list(self.layer_names_in_order()),
            layer_operations={
                name: op.value for name, op in self.layer_ops.items()
            },
            layer_no_kerf=dict(self.layer_no_kerf),
            layer_defaults={
                name: copy.deepcopy(defaults)
                for name, defaults in self.layer_defaults.items()
            },
            contours={
                contour_id: override
                for contour_id, override in self.overrides.items()
                if not override.is_empty()
            },
            lead_settings=copy.deepcopy(self.settings.lead_settings),
            tab_width=self.settings.tab_width,
            placement=copy.deepcopy(self.placement),
        )
        error = save_sidecar(self.source_path, data)
        self.sidecar_error = error
        if error and error not in self.sidecar_warnings:
            self.sidecar_warnings.append(error)
        self.sidecar_data = data
        return error

    def _save_presets(self) -> None:
        self.presets.layer_operations = {
            name: op.value for name, op in self.layer_ops.items()
        }
        self.presets.layer_no_kerf = dict(self.layer_no_kerf)
        self.presets.layer_defaults = {
            name: copy.deepcopy(defaults)
            for name, defaults in self.layer_defaults.items()
            if not defaults.is_empty()
        }
        self.presets.lead_settings = copy.deepcopy(self.settings.lead_settings)
        self.presets.tab_width = self.settings.tab_width
        error = save_presets(self.presets, self.presets_path)
        if error and error not in self.sidecar_warnings:
            self.sidecar_warnings.append(error)

    # -- Regeneration ---------------------------------------------------------

    def regenerate(self) -> Toolpath:
        if self.model is None:
            self.toolpath = Toolpath()
            self.warnings = []
            self.ui_warnings = []
            self.placement_bbox = None
            self.placement_offset = (0.0, 0.0)
            self.origin_marker = None
            self.perforation_layouts = {}
            return self.toolpath
        for layer in self.model.layers:
            layer.operation = self.layer_ops.get(layer.name, layer.operation)
            layer.no_kerf_compensation = self.layer_no_kerf.get(
                layer.name, layer.no_kerf_compensation
            )
            layer.defaults = copy.deepcopy(
                self.layer_defaults.get(layer.name, LayerDefaults())
            )
        for contour in self.model.contours:
            contour.operation = self.layer_ops.get(contour.layer, contour.operation)
        self.ui_warnings = []
        self.toolpath = build_toolpath(
            self.model,
            self.process,
            self.settings,
            overrides=self.overrides,
            layer_order=self.layer_names_in_order(),
        )
        self.perforation_layouts = {}
        layers_by_name = {layer.name: layer for layer in self.model.layers}
        for contour in self.model.contours:
            contour_id = contour.id
            override = self.overrides.get(contour_id)
            contour_cut_style = (
                override.cut_style if override is not None else None
            )
            layer = layers_by_name.get(contour.layer)
            layer_cut_style = (
                layer.defaults.cut_style if layer is not None else None
            )
            if contour_cut_style is not None:
                effective_style = contour_cut_style
                count_is_explicit = True
            elif layer_cut_style is not None:
                effective_style = layer_cut_style
                count_is_explicit = False
            else:
                continue
            if (
                effective_style.style is not CutStyle.PERFORATE
                or contour.closed
            ):
                continue
            settings = effective_style.perforate
            length = segments_length(contour.segments)
            requested_count = (
                settings.cut_count
                if count_is_explicit
                else default_cut_count(
                    length, settings.cut_size, settings.placement
                )
            )
            layout = calculate_layout(
                length,
                settings.cut_size,
                requested_count,
                settings.placement,
            )
            self.perforation_layouts[contour_id] = layout
            if count_is_explicit and settings.cut_count != layout.count:
                settings.cut_count = layout.count
        self.placement_bbox = cut_bbox(self.model, self.overrides)
        self.placement_offset = placement_translation(
            self.placement, self.placement_bbox
        )
        self.origin_marker = origin_marker_point(
            self.placement, self.placement_bbox
        )
        self.warnings = list(self.toolpath.warnings)
        return self.toolpath

    def generate_lines(self) -> list[str]:
        self.regenerate()
        dx, dy = self.placement_offset
        placed = translate_toolpath(self.toolpath, dx, dy)
        return emit_gcode(placed, self.process)

    # -- Mutations ------------------------------------------------------------

    def set_process(
        self, process: ProcessSnapshot, regenerate: bool = True
    ) -> bool:
        old = (
            self.process.metric,
            self.process.kerf,
            self.process.thickness,
        )
        self.process = process
        new = (process.metric, process.kerf, process.thickness)
        changed = old != new
        if regenerate and self.model is not None:
            self.regenerate()
        return changed

    def default_perforate_settings(
        self, contour_id: str
    ) -> Optional[PerforateSettings]:
        contour = self.contour(contour_id)
        if contour is None or contour.closed:
            return None
        unit = machine_unit_mm(self.metric)
        cut_size = 20.0 / unit
        placement = PerforatePlacement.CENTER
        count = default_cut_count(
            segments_length(contour.segments), cut_size, placement
        )
        return PerforateSettings(
            cut_size=cut_size, cut_count=count, placement=placement
        )

    def perforation_preview(
        self,
        contour_id: str,
        cut_size: float,
        cut_count: int,
        placement: PerforatePlacement,
    ):
        contour = self.contour(contour_id)
        if contour is None or contour.closed:
            return None
        return calculate_layout(
            segments_length(contour.segments),
            cut_size,
            cut_count,
            placement,
        )

    @staticmethod
    def _normalize_tab_fractions(tabs) -> list[float]:
        values: list[float] = []
        for value in tabs:
            try:
                fraction = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(fraction):
                values.append(fraction % 1.0)
        values.sort()
        return values

    def set_tab_width(self, width: float) -> None:
        try:
            value = max(0.0, float(width))
        except (TypeError, ValueError):
            return
        if self.settings.tab_width == value:
            return
        if self.model is None:
            self.settings.tab_width = value
            return
        self._push_undo()
        self.settings.tab_width = value
        self.regenerate()
        self._persist()
        self._save_presets()

    def set_tabs(self, contour_id: str, tabs) -> bool:
        contour = self.contour(contour_id)
        if contour is None or not contour.closed:
            return False
        normalized = self._normalize_tab_fractions(tabs)
        if normalized == self.current_override(contour_id).tabs:
            return False

        def mutate(override: ContourOverride) -> None:
            override.tabs = normalized
            if not override.tabs:
                override.tab_leads = False

        self._mutate_override(contour_id, mutate)
        return True

    def add_tab(self, contour_id: str, fraction: float) -> bool:
        contour = self.contour(contour_id)
        if contour is None or not contour.closed:
            return False
        tabs = list(self.current_override(contour_id).tabs)
        tabs.append(fraction)
        return self.set_tabs(contour_id, tabs)

    def move_tab(
        self, contour_id: str, index: int, fraction: float
    ) -> bool:
        tabs = list(self.current_override(contour_id).tabs)
        if index < 0 or index >= len(tabs):
            return False
        tabs[index] = fraction
        return self.set_tabs(contour_id, tabs)

    def remove_tab(self, contour_id: str, index: int) -> bool:
        tabs = list(self.current_override(contour_id).tabs)
        if index < 0 or index >= len(tabs):
            return False
        tabs.pop(index)
        return self.set_tabs(contour_id, tabs)

    def clear_tabs(self, contour_id: str) -> bool:
        return self.set_tabs(contour_id, [])

    def batch_clear_tabs(self, contour_ids) -> None:
        if self.model is None:
            return
        ids = [
            cid
            for cid in contour_ids
            if self.contour(cid) is not None
            and self.current_override(cid).tabs
        ]
        if not ids:
            return
        self._push_undo()
        for contour_id in ids:
            override = copy.deepcopy(self.current_override(contour_id))
            override.tabs = []
            override.tab_leads = False
            if override.is_empty():
                self.overrides.pop(contour_id, None)
            else:
                self.overrides[contour_id] = override
        self.regenerate()
        self._persist()

    def batch_set_tab_leads(self, contour_ids, enabled: bool) -> None:
        if self.model is None:
            return
        value = bool(enabled)
        ids = [
            cid
            for cid in contour_ids
            if self.contour(cid) is not None
            and self.contour(cid).closed
            and self.current_override(cid).tabs
            and self.current_override(cid).tab_leads != value
        ]
        if not ids:
            return

        def mutate(override: ContourOverride) -> None:
            override.tab_leads = value if override.tabs else False

        self.batch_update_overrides(ids, mutate)

    def set_tab_leads(self, contour_id: str, enabled: bool) -> bool:
        contour = self.contour(contour_id)
        if contour is None or not contour.closed:
            return False
        current = self.current_override(contour_id)
        value = bool(enabled) and bool(current.tabs)
        if current.tab_leads == value:
            return False

        def mutate(override: ContourOverride) -> None:
            override.tab_leads = value

        self._mutate_override(contour_id, mutate)
        return True

    def set_cut_style(
        self, contour_id: str, cut_style: Optional[CutStyleOverride]
    ) -> None:
        def mutate(override: ContourOverride) -> None:
            override.cut_style = copy.deepcopy(cut_style)

        self._mutate_override(contour_id, mutate)

    def set_perforate_settings(
        self, contour_id: str, settings: PerforateSettings
    ) -> None:
        def mutate(override: ContourOverride) -> None:
            if override.cut_style is None:
                override.cut_style = CutStyleOverride(
                    style=CutStyle.PERFORATE
                )
            override.cut_style.style = CutStyle.PERFORATE
            override.cut_style.perforate = copy.deepcopy(settings)

        self._mutate_override(contour_id, mutate)

    def set_placement(self, placement: Placement) -> None:
        if self.model is None:
            self.placement = copy.deepcopy(placement)
            return
        if placement == self.placement:
            return
        self._push_undo()
        self.placement = copy.deepcopy(placement)
        self.regenerate()
        self._persist()

    def set_layer_defaults(
        self, layer_name: str, defaults: LayerDefaults
    ) -> None:
        if self.model is None:
            return
        current = self.layer_defaults.get(layer_name, LayerDefaults())
        if current == defaults:
            return
        self._push_undo()
        self.layer_defaults[layer_name] = copy.deepcopy(defaults)
        self.regenerate()
        self._persist()
        self._save_presets()

    def set_layer_order(self, layer_order) -> None:
        if self.model is None:
            return
        known = [layer.name for layer in self.model.layers]
        normalized = [name for name in layer_order if name in known]
        normalized.extend(name for name in known if name not in normalized)
        if normalized == self.layer_names_in_order():
            return
        self._push_undo()
        self.layer_order = normalized
        self.regenerate()
        self._persist()

    def move_layer(self, layer_name: str, delta: int) -> None:
        if self.model is None or not delta:
            return
        names = self.layer_names_in_order()
        if layer_name not in names:
            return
        index = names.index(layer_name)
        target = max(0, min(len(names) - 1, index + int(delta)))
        if target == index:
            return
        names.insert(target, names.pop(index))
        self.set_layer_order(names)

    def set_layer_no_kerf(self, layer_name: str, no_kerf: bool) -> None:
        if self.model is None:
            return
        if bool(self.layer_no_kerf.get(layer_name, False)) == bool(no_kerf):
            return
        self._push_undo()
        self.layer_no_kerf[layer_name] = bool(no_kerf)
        self.regenerate()
        self._persist()
        self._save_presets()

    def set_layer_operation(self, layer_name: str, operation: Operation) -> None:
        if self.model is None:
            return
        current = self.layer_ops.get(layer_name)
        if current is operation:
            return
        self._push_undo()
        self.layer_ops[layer_name] = operation
        self.regenerate()
        self._persist()
        self._save_presets()

    def update_override(self, contour_id: str, override: ContourOverride) -> None:
        if self.model is None:
            return
        if override.is_empty():
            if contour_id not in self.overrides:
                return
            self._push_undo()
            self.overrides.pop(contour_id, None)
        else:
            self._push_undo()
            self.overrides[contour_id] = override
        self.regenerate()
        self._persist()

    def _mutate_override(self, contour_id: str, mutator) -> None:
        override = copy.deepcopy(self.current_override(contour_id))
        mutator(override)
        self.update_override(contour_id, override)

    def set_anchor(self, contour_id: str, fraction: float) -> None:
        def mutate(override: ContourOverride) -> None:
            override.anchor_fraction = max(0.0, min(0.999999, fraction % 1.0))

        self._mutate_override(contour_id, mutate)
        self.selected_contour_id = contour_id

    def set_lead_override(
        self, contour_id: str, which: str, lead_override: Optional[LeadOverride]
    ) -> None:
        def mutate(override: ContourOverride) -> None:
            if which == "in":
                override.lead_in = lead_override
            else:
                override.lead_out = lead_override

        self._mutate_override(contour_id, mutate)

    @staticmethod
    def _reverse_override_tabs(override: ContourOverride) -> None:
        if override.tabs:
            override.tabs = sorted(
                (1.0 - fraction) % 1.0 for fraction in override.tabs
            )

    def reverse_contour(self, contour_id: str) -> None:
        def mutate(override: ContourOverride) -> None:
            override.reversed = not override.reversed
            self._reverse_override_tabs(override)

        self._mutate_override(contour_id, mutate)

    def flip_role(self, contour_id: str) -> None:
        contour = self.contour(contour_id)
        if contour is None or not contour.closed:
            return
        current = self.current_override(contour_id).role or contour.role
        new_role = Role.HOLE if current is Role.OUTER else Role.OUTER

        def mutate(override: ContourOverride) -> None:
            override.role = new_role

        self._mutate_override(contour_id, mutate)

    def ignore_contour(self, contour_id: str, ignored: bool = True) -> None:
        def mutate(override: ContourOverride) -> None:
            override.ignored = ignored

        self._mutate_override(contour_id, mutate)

    def reset_contour(self, contour_id: str) -> None:
        self.update_override(contour_id, ContourOverride())

    def reset_all_leads(self) -> None:
        if self.model is None:
            return
        self._push_undo()
        for contour_id, override in list(self.overrides.items()):
            override.anchor_fraction = None
            override.lead_in = None
            override.lead_out = None
            if override.is_empty():
                self.overrides.pop(contour_id, None)
        self.regenerate()
        self._persist()

    def set_lead_settings(self, lead_settings: LeadSettings) -> None:
        if self.model is None:
            return
        self._push_undo()
        self.settings.lead_settings = copy.deepcopy(lead_settings)
        self.regenerate()
        self._persist()
        self._save_presets()

    def apply_overrides(
        self,
        updates: dict[str, ContourOverride],
        warnings=None,
    ) -> None:
        if self.model is None or not updates:
            return
        valid = {
            contour_id: copy.deepcopy(override)
            for contour_id, override in updates.items()
            if self.contour(contour_id) is not None
        }
        if not valid:
            return
        self._push_undo()
        for contour_id, override in valid.items():
            if override.is_empty():
                self.overrides.pop(contour_id, None)
            else:
                self.overrides[contour_id] = override
        self.regenerate()
        self._persist()
        self.ui_warnings = list(warnings or [])

    def effective_cut_style(self, contour_id: str) -> CutStyleOverride:
        override = self.overrides.get(contour_id)
        if override is not None and override.cut_style is not None:
            return override.cut_style
        contour = self.contour(contour_id)
        if contour is not None and self.model is not None:
            for layer in self.model.layers:
                if (
                    layer.name == contour.layer
                    and layer.defaults.cut_style is not None
                ):
                    return layer.defaults.cut_style
        return CutStyleOverride(style=CutStyle.NORMAL)

    def batch_update_overrides(self, contour_ids, mutator) -> None:
        if self.model is None:
            return
        ids = [cid for cid in contour_ids if self.contour(cid) is not None]
        if not ids:
            return
        self._push_undo()
        for contour_id in ids:
            override = copy.deepcopy(self.current_override(contour_id))
            mutator(override)
            if override.is_empty():
                self.overrides.pop(contour_id, None)
            else:
                self.overrides[contour_id] = override
        self.regenerate()
        self._persist()

    def batch_set_ignored(self, contour_ids, ignored: bool = True) -> None:
        def mutate(override: ContourOverride) -> None:
            override.ignored = bool(ignored)

        self.batch_update_overrides(contour_ids, mutate)

    def batch_reverse(self, contour_ids) -> None:
        def mutate(override: ContourOverride) -> None:
            override.reversed = not override.reversed
            DxfWorkspaceState._reverse_override_tabs(override)

        self.batch_update_overrides(contour_ids, mutate)

    def batch_flip_roles(self, contour_ids) -> None:
        roles: dict[str, Role] = {}
        for contour_id in contour_ids:
            contour = self.contour(contour_id)
            if contour is None or not contour.closed:
                continue
            current = self.current_override(contour_id).role or contour.role
            roles[contour_id] = (
                Role.HOLE if current is Role.OUTER else Role.OUTER
            )

        if not roles:
            return
        self._push_undo()
        for contour_id, role in roles.items():
            override = copy.deepcopy(self.current_override(contour_id))
            override.role = role
            self.overrides[contour_id] = override
        self.regenerate()
        self._persist()

    def batch_reset(self, contour_ids) -> None:
        if self.model is None:
            return
        ids = [cid for cid in contour_ids if self.contour(cid) is not None]
        if not ids:
            return
        if not any(contour_id in self.overrides for contour_id in ids):
            return
        self._push_undo()
        for contour_id in ids:
            self.overrides.pop(contour_id, None)
        self.regenerate()
        self._persist()

    def batch_clear_override_section(
        self, contour_ids, section: str
    ) -> None:
        if self.model is None or section not in (
            "lead_in",
            "lead_out",
            "cut_style",
        ):
            return
        ids = [cid for cid in contour_ids if self.contour(cid) is not None]
        updates: dict[str, ContourOverride] = {}
        for contour_id in ids:
            override = self.overrides.get(contour_id)
            if override is None or getattr(override, section) is None:
                continue
            cleared = copy.deepcopy(override)
            setattr(cleared, section, None)
            updates[contour_id] = cleared
        if not updates:
            return
        self._push_undo()
        for contour_id, override in updates.items():
            if override.is_empty():
                self.overrides.pop(contour_id, None)
            else:
                self.overrides[contour_id] = override
        self.regenerate()
        self._persist()

    def select_contour(
        self, contour_id: Optional[str], additive: bool = False
    ) -> None:
        if contour_id is None:
            self.selected_contour_id = None
            self.selected_contour_ids = []
            return
        if additive:
            if contour_id in self.selected_contour_ids:
                self.selected_contour_ids.remove(contour_id)
                if self.selected_contour_id == contour_id:
                    self.selected_contour_id = (
                        self.selected_contour_ids[-1]
                        if self.selected_contour_ids
                        else None
                    )
            else:
                self.selected_contour_ids.append(contour_id)
                self.selected_contour_id = contour_id
        else:
            self.selected_contour_ids = [contour_id]
            self.selected_contour_id = contour_id

    def toggle_contour_selection(self, contour_id: str) -> None:
        self.select_contour(contour_id, additive=True)
