"""DXF workspace tab widget: layer mapping, defaults, warnings, and editor."""
from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QInputDialog,
    QListWidgetItem,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..dxf.model import (
    ContourOverride,
    CutStyle,
    CutStyleOverride,
    DxfWarning,
    LayerDefaults,
    LeadOverride,
    LeadSettings,
    LeadType,
    Operation,
    PerforatePlacement,
    PerforateSettings,
    Placement,
    PlacementMode,
    Role,
)
from ..dxf.perforate import default_cut_count, segments_length
from ..dxf.presets import Presets
from ..dxf.workspace import DxfWorkspaceState
from ..dxf_service import export_path_for
from .dxf_file_table import MkDxfFileTableView
from .toolpath_view import ToolpathView

LEAD_IN_TYPES = [
    ("Line tangent", LeadType.LINE_TANGENT),
    ("Line angled", LeadType.LINE_ANGLED),
    ("Arc CW", LeadType.ARC_CW),
    ("Arc CCW", LeadType.ARC_CCW),
    ("None", LeadType.NONE),
]

LEAD_OUT_TYPES = [
    ("None", LeadType.NONE),
    ("Line tangent", LeadType.LINE_TANGENT),
    ("Line angled", LeadType.LINE_ANGLED),
    ("Arc CW", LeadType.ARC_CW),
    ("Arc CCW", LeadType.ARC_CCW),
    ("Overburn", LeadType.OVERBURN),
]

MIXED_VALUE = "__mixed__"
MIXED_TEXT = "Mixed"
_NO_CHANGE = object()


class DxfWorkspace(QWidget):
    """Integrated DXF tab at the same level as the QuickShape workspace."""

    def __init__(self, parent=None, state: Optional[DxfWorkspaceState] = None) -> None:
        super().__init__(parent)
        self.state = state if state is not None else DxfWorkspaceState()
        self.service = None
        self._updating = False
        self._dxf_open_dialog = None
        self._dxf_file_view = None
        self._layer_no_kerf_checks = {}
        self._selected_layer_name: Optional[str] = None
        self._mixed_fields = set()
        self._staged_fields = set()
        self._control_key_map = {}
        self._layer_control_key_map = {}
        self._build_ui()
        self._bind_dxf_dialog()
        self._refresh_all(fit=False)

    # -- Setup ----------------------------------------------------------------

    def bind_service(self, service) -> None:
        self.service = service

    def _build_ui(self) -> None:
        ui_path = Path(__file__).with_name("dxf_workspace.ui")
        loader = QUiLoader()
        loaded = loader.load(str(ui_path), self)
        if loaded is None:
            raise RuntimeError(f"Could not load DXF workspace UI: {ui_path}")
        self.ui = loaded
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.ui)

        for child in self.ui.findChildren(QWidget):
            name = child.objectName()
            if name:
                setattr(self, name, child)

        self.layer_table.setHorizontalHeaderLabels(
            ["Layer", "Entities", "Operation", "No Kerf"]
        )
        self.layer_table.horizontalHeader().setStretchLastSection(True)
        self.layer_table.verticalHeader().setVisible(False)
        self.layer_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.layer_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.layer_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.layer_table.itemSelectionChanged.connect(
            self._on_layer_selection_changed
        )

        self.view = ToolpathView(self.view_container)
        self.view.setMinimumSize(420, 360)
        view_layout = self.view_container.layout()
        view_layout.setContentsMargins(0, 0, 0, 0)
        view_layout.addWidget(self.view)
        self.splitter.setStretchFactor(1, 1)

        self._setup_override_controls()
        self._populate_combos()
        self._setup_placement_controls()
        self._setup_cut_style_controls()
        self._setup_layer_default_controls()
        self._build_control_key_map()
        self._connect_signals()

    def _setup_placement_controls(self) -> None:
        self._placement_group = QButtonGroup(self)
        self._placement_group.setExclusive(True)
        self._placement_buttons = {
            PlacementMode.DXF_ORIGIN: self.btn_origin_dxf,
            PlacementMode.BOTTOM_LEFT: self.btn_origin_bottom_left,
            PlacementMode.BOTTOM_RIGHT: self.btn_origin_bottom_right,
            PlacementMode.TOP_LEFT: self.btn_origin_top_left,
            PlacementMode.TOP_RIGHT: self.btn_origin_top_right,
            PlacementMode.CENTER: self.btn_origin_center,
            PlacementMode.CUSTOM_OFFSET: self.btn_origin_custom,
        }
        for mode, button in self._placement_buttons.items():
            self._placement_group.addButton(button)
            button.toggled.connect(self._on_placement_control_changed)
        self.spin_origin_offset_x.valueChanged.connect(
            self._on_placement_control_changed
        )
        self.spin_origin_offset_y.valueChanged.connect(
            self._on_placement_control_changed
        )
        self.btn_origin_reset.clicked.connect(self._reset_placement)

    def _setup_cut_style_controls(self) -> None:
        self.cmb_cut_style.addItem("Use layer/global default", None)
        self.cmb_cut_style.addItem("Normal Cut", CutStyle.NORMAL.value)
        self.cmb_cut_style.addItem("Perforate", CutStyle.PERFORATE.value)
        self.cmb_perforate_placement.addItem(
            "Center", PerforatePlacement.CENTER.value
        )
        self.cmb_perforate_placement.addItem(
            "Ends", PerforatePlacement.ENDS.value
        )
        self.cmb_cut_style.currentIndexChanged.connect(
            self._on_override_control_changed
        )
        self.cmb_perforate_placement.currentIndexChanged.connect(
            self._on_override_control_changed
        )
        self.spin_perforate_cut_size.valueChanged.connect(
            self._on_override_control_changed
        )
        self.spin_perforate_count.valueChanged.connect(
            self._on_override_control_changed
        )

    def _setup_override_controls(self) -> None:
        self._override_controls = {
            "in": {
                "enabled": self.cmb_override_in_enabled,
                "type": self.cmb_override_in_type,
                "use_length": self.chk_override_in_use_length,
                "length": self.spin_override_in_length,
                "use_radius": self.chk_override_in_use_radius,
                "radius": self.spin_override_in_radius,
                "use_angle": self.chk_override_in_use_angle,
                "angle": self.spin_override_in_angle,
                "use_sweep": self.chk_override_in_use_sweep,
                "sweep": self.spin_override_in_sweep,
            },
            "out": {
                "enabled": self.cmb_override_out_enabled,
                "type": self.cmb_override_out_type,
                "use_length": self.chk_override_out_use_length,
                "length": self.spin_override_out_length,
                "use_radius": self.chk_override_out_use_radius,
                "radius": self.spin_override_out_radius,
                "use_sweep": self.chk_override_out_use_sweep,
                "sweep": self.spin_override_out_sweep,
            },
        }

    def _setup_layer_default_controls(self) -> None:
        for combo in (
            self.cmb_layer_in_enabled,
            self.cmb_layer_out_enabled,
        ):
            combo.addItem("Use global default", None)
            combo.addItem("Enabled", True)
            combo.addItem("Disabled", False)
        self.cmb_layer_in_type.addItem("Use global default", None)
        for label, value in LEAD_IN_TYPES:
            self.cmb_layer_in_type.addItem(label, value.value)
        self.cmb_layer_out_type.addItem("Use global default", None)
        for label, value in LEAD_OUT_TYPES:
            self.cmb_layer_out_type.addItem(label, value.value)
        self.cmb_layer_cut_style.addItem("Use global default", None)
        self.cmb_layer_cut_style.addItem("Normal Cut", CutStyle.NORMAL.value)
        self.cmb_layer_cut_style.addItem(
            "Perforate", CutStyle.PERFORATE.value
        )
        self.cmb_layer_perforate_placement.addItem(
            "Center", PerforatePlacement.CENTER.value
        )
        self.cmb_layer_perforate_placement.addItem(
            "Ends", PerforatePlacement.ENDS.value
        )
        self._layer_control_key_map = {
            self.cmb_layer_in_enabled: "in_enabled",
            self.cmb_layer_in_type: "in_type",
            self.chk_layer_in_use_length: "in_use_length",
            self.spin_layer_in_length: "in_length",
            self.chk_layer_in_use_radius: "in_use_radius",
            self.spin_layer_in_radius: "in_radius",
            self.chk_layer_in_use_angle: "in_use_angle",
            self.spin_layer_in_angle: "in_angle",
            self.chk_layer_in_use_sweep: "in_use_sweep",
            self.spin_layer_in_sweep: "in_sweep",
            self.cmb_layer_out_enabled: "out_enabled",
            self.cmb_layer_out_type: "out_type",
            self.chk_layer_out_use_length: "out_use_length",
            self.spin_layer_out_length: "out_length",
            self.chk_layer_out_use_radius: "out_use_radius",
            self.spin_layer_out_radius: "out_radius",
            self.chk_layer_out_use_sweep: "out_use_sweep",
            self.spin_layer_out_sweep: "out_sweep",
            self.cmb_layer_cut_style: "cut_style",
            self.spin_layer_perforate_cut_size: "perf_cut_size",
            self.cmb_layer_perforate_placement: "perf_placement",
        }
        for widget in self._layer_control_key_map:
            if isinstance(widget, QCheckBox):
                widget.stateChanged.connect(
                    self._on_layer_default_control_changed
                )
            elif isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(
                    self._on_layer_default_control_changed
                )
            else:
                widget.valueChanged.connect(
                    self._on_layer_default_control_changed
                )

    def _build_control_key_map(self) -> None:
        self._control_key_map = {
            self.chk_ignore_contour: "ignored",
            self.cmb_cut_style: "cut_style",
            self.spin_perforate_cut_size: "perf_cut_size",
            self.spin_perforate_count: "perf_cut_count",
            self.cmb_perforate_placement: "perf_placement",
        }
        for side, controls in self._override_controls.items():
            for field, widget in controls.items():
                self._control_key_map[widget] = f"{side}_{field}"

    def _populate_combos(self) -> None:
        for label, value in LEAD_IN_TYPES:
            self.cmb_lead_in_type.addItem(label, value.value)
        for label, value in LEAD_OUT_TYPES:
            self.cmb_lead_out_type.addItem(label, value.value)
        for combo in (self.cmb_override_in_enabled, self.cmb_override_out_enabled):
            combo.addItem("Use default", None)
            combo.addItem("Enabled", True)
            combo.addItem("Disabled", False)
        self.cmb_override_in_type.addItem("Use default", None)
        for label, value in LEAD_IN_TYPES:
            self.cmb_override_in_type.addItem(label, value.value)
        self.cmb_override_out_type.addItem("Use default", None)
        for label, value in LEAD_OUT_TYPES:
            self.cmb_override_out_type.addItem(label, value.value)

    def _connect_signals(self) -> None:
        self.btn_open.clicked.connect(self._open_dxf)
        self.btn_generate.clicked.connect(self._generate)
        self.btn_export.clicked.connect(self._export)
        self.btn_reset_leads.clicked.connect(self._reset_leads)
        self.btn_undo.clicked.connect(self._undo)
        self.btn_redo.clicked.connect(self._redo)
        self.btn_multi_select.toggled.connect(self._on_multi_select_toggled)
        self.btn_place_tabs.toggled.connect(self._on_place_tabs_toggled)
        self.view.contourSelected.connect(self._on_view_selected)
        self.view.contourToggled.connect(self._on_view_toggled)
        self.view.anchorDragged.connect(self._on_anchor_dragged)
        self.view.tabPlaced.connect(self._on_tab_placed)
        self.view.tabMoved.connect(self._on_tab_moved)
        self.view.tabRemoved.connect(self._on_tab_removed)
        self.spin_tab_width.valueChanged.connect(self._on_tab_width_changed)
        self.chk_tabs_leads.toggled.connect(self._on_tab_leads_toggled)
        self.btn_remove_last_tab.clicked.connect(self._on_remove_last_tab)
        self.btn_clear_tabs.clicked.connect(self._on_clear_tabs)
        self.warning_list.itemClicked.connect(self._on_warning_clicked)
        self.chk_ignore_contour.stateChanged.connect(
            self._on_override_control_changed
        )
        self.btn_apply_selected.clicked.connect(self._apply_staged_fields)
        self.btn_reverse.clicked.connect(self._reverse_contour)
        self.btn_flip.clicked.connect(self._flip_contour)
        self.btn_reset_contour.clicked.connect(self._reset_contour)
        self.btn_layer_up.clicked.connect(lambda: self._move_selected_layer(-1))
        self.btn_layer_down.clicked.connect(
            lambda: self._move_selected_layer(1)
        )
        self.btn_reset_lead_in.clicked.connect(
            lambda: self._reset_override_section("lead_in")
        )
        self.btn_reset_lead_out.clicked.connect(
            lambda: self._reset_override_section("lead_out")
        )
        self.btn_reset_cut_style.clicked.connect(
            lambda: self._reset_override_section("cut_style")
        )

        for widget in (
            self.chk_lead_in,
            self.cmb_lead_in_type,
            self.chk_lead_out,
            self.cmb_lead_out_type,
        ):
            if isinstance(widget, QCheckBox):
                widget.toggled.connect(self._on_lead_defaults_changed)
            else:
                widget.currentIndexChanged.connect(self._on_lead_defaults_changed)
        for spin in (
            self.spin_lead_in_length,
            self.spin_lead_in_radius,
            self.spin_lead_in_angle,
            self.spin_lead_in_sweep,
            self.spin_lead_out_length,
            self.spin_lead_out_radius,
            self.spin_lead_out_sweep,
            self.spin_overburn_length,
        ):
            spin.valueChanged.connect(self._on_lead_defaults_changed)
        for controls in self._override_controls.values():
            for widget in controls.values():
                if isinstance(widget, QCheckBox):
                    widget.stateChanged.connect(self._on_override_control_changed)
                elif isinstance(widget, QComboBox):
                    widget.currentIndexChanged.connect(
                        self._on_override_control_changed
                    )
                else:
                    widget.valueChanged.connect(
                        self._on_override_control_changed
                    )

    # -- Refresh --------------------------------------------------------------

    def _unit_label(self) -> str:
        return "mm" if self.state.metric else "in"

    def _refresh_all(self, fit: bool = False) -> None:
        self._updating = True
        try:
            self._refresh_layers()
            self._refresh_lead_defaults()
            self._refresh_selected()
            self._refresh_placement()
            self._refresh_layer_defaults()
            self._refresh_warnings()
            self._refresh_buttons()
            self.view.set_data(
                self.state.model,
                self.state.toolpath,
                self.state.selected_contour_id,
                fit=fit,
                kerf_width=self.state.process.kerf,
                origin_marker=self.state.origin_marker,
                selected_ids=self.state.selected_contour_ids,
            )
        finally:
            self._updating = False

    def _refresh_view_and_status(self) -> None:
        self._updating = True
        try:
            self._refresh_selected()
            self._refresh_warnings()
            self._refresh_buttons()
            self._refresh_placement()
            self.view.set_data(
                self.state.model,
                self.state.toolpath,
                self.state.selected_contour_id,
                fit=False,
                kerf_width=self.state.process.kerf,
                origin_marker=self.state.origin_marker,
                selected_ids=self.state.selected_contour_ids,
            )
        finally:
            self._updating = False

    def _refresh_layers(self) -> None:
        model = self.state.model
        selected_layer = self._selected_layer_name
        self.layer_table.setRowCount(0)
        self._layer_no_kerf_checks = {}
        if model is None:
            self._selected_layer_name = None
            self._update_layer_order_buttons()
            return
        layers = self.state.ordered_layers()
        self.layer_table.setRowCount(len(layers))
        for row, layer in enumerate(layers):
            name_item = QTableWidgetItem(layer.name)
            name_item.setToolTip(f"Colour {layer.color}")
            name_item.setForeground(Qt.GlobalColor.white)
            self.layer_table.setItem(row, 0, name_item)
            count_item = QTableWidgetItem(str(layer.entity_count))
            self.layer_table.setItem(row, 1, count_item)
            combo = QComboBox()
            combo.addItem("Cut", Operation.CUT.value)
            combo.addItem("Ignore", Operation.IGNORE.value)
            op = self.state.effective_layer_operation(layer.name)
            index = combo.findData(op.value)
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.currentIndexChanged.connect(
                lambda idx, layer_name=layer.name, combo=combo:
                    self._on_layer_operation_changed(layer_name, idx, combo)
            )
            self.layer_table.setCellWidget(row, 2, combo)
            no_kerf = QCheckBox()
            no_kerf.setToolTip("No kerf compensation")
            no_kerf.setChecked(
                bool(self.state.layer_no_kerf.get(layer.name, False))
            )
            no_kerf.setEnabled(op is Operation.CUT)
            no_kerf.toggled.connect(
                lambda checked, layer_name=layer.name:
                    self._on_layer_no_kerf_changed(layer_name, checked)
            )
            self.layer_table.setCellWidget(row, 3, no_kerf)
            self._layer_no_kerf_checks[layer.name] = no_kerf

        selected_row = None
        if selected_layer is not None:
            for row in range(self.layer_table.rowCount()):
                item = self.layer_table.item(row, 0)
                if item is not None and item.text() == selected_layer:
                    selected_row = row
                    break
        self.layer_table.blockSignals(True)
        try:
            if selected_row is None:
                self.layer_table.clearSelection()
                self._selected_layer_name = None
            else:
                self.layer_table.selectRow(selected_row)
        finally:
            self.layer_table.blockSignals(False)
        self._update_layer_order_buttons()

    def _update_layer_order_buttons(self) -> None:
        enabled_up = False
        enabled_down = False
        if self.state.model is not None and self._selected_layer_name:
            names = self.state.layer_names_in_order()
            if self._selected_layer_name in names:
                index = names.index(self._selected_layer_name)
                enabled_up = index > 0
                enabled_down = index < len(names) - 1
        self.btn_layer_up.setEnabled(enabled_up)
        self.btn_layer_down.setEnabled(enabled_down)

    def _move_selected_layer(self, delta: int) -> None:
        if self._updating or self.state.model is None:
            return
        layer_name = self._selected_layer_name
        if not layer_name:
            return
        self.state.move_layer(layer_name, delta)
        self._clear_selection_ui_state()
        self._refresh_all(fit=False)

    def _on_layer_selection_changed(self) -> None:
        if self._updating:
            return
        rows = self.layer_table.selectionModel().selectedRows()
        if not rows:
            self._selected_layer_name = None
        else:
            item = self.layer_table.item(rows[0].row(), 0)
            self._selected_layer_name = item.text() if item is not None else None
        self._updating = True
        try:
            self._refresh_layer_defaults()
            self._update_layer_order_buttons()
        finally:
            self._updating = False

    def _refresh_layer_defaults(self) -> None:
        layer_name = self._selected_layer_name
        if self.state.model is None or layer_name is None:
            self.layer_defaults_group.setEnabled(False)
            self.lbl_layer_defaults_target.setText(
                "Select a layer row to edit its defaults"
            )
            return
        self.layer_defaults_group.setEnabled(True)
        self.lbl_layer_defaults_target.setText(
            f"Defaults for layer '{layer_name}'"
        )
        defaults = self.state.layer_defaults.get(layer_name, LayerDefaults())
        unit = self._unit_label()
        for side in ("in", "out"):
            prefix = f"layer_{side}"
            lead = getattr(defaults, f"lead_{side}") or LeadOverride()
            enabled_combo = getattr(self, f"cmb_{prefix}_enabled")
            type_combo = getattr(self, f"cmb_{prefix}_type")
            self._set_combo_data(enabled_combo, lead.enabled)
            self._set_combo_data(type_combo, lead.type)
            for field in ("length", "radius", "angle", "sweep"):
                spin = getattr(self, f"spin_{prefix}_{field}", None)
                if spin is None:
                    continue
                use_widget = getattr(self, f"chk_{prefix}_use_{field}")
                value = getattr(lead, field)
                use_widget.setChecked(value is not None)
                spin.setEnabled(value is not None)
                if value is None:
                    value = self._default_lead_value(side, field)
                spin.setValue(float(value))
                spin.setSuffix(
                    f" {unit}" if field in ("length", "radius") else " deg"
                )
        cut_style = defaults.cut_style
        if cut_style is None:
            self._set_combo_data(self.cmb_layer_cut_style, None)
            self.layer_cut_style_stack.setCurrentIndex(0)
            cut_size = 20.0 / (25.4 if not self.state.metric else 1.0)
            placement = PerforatePlacement.CENTER
        else:
            style = cut_style.style
            self._set_combo_data(self.cmb_layer_cut_style, style)
            self.layer_cut_style_stack.setCurrentIndex(
                1 if style is CutStyle.PERFORATE else 0
            )
            if style is CutStyle.PERFORATE:
                cut_size = cut_style.perforate.cut_size
                placement = cut_style.perforate.placement
            else:
                cut_size = 20.0 / (25.4 if not self.state.metric else 1.0)
                placement = PerforatePlacement.CENTER
        self.spin_layer_perforate_cut_size.setValue(cut_size)
        self.spin_layer_perforate_cut_size.setSuffix(f" {unit}")
        self._set_combo_data(self.cmb_layer_perforate_placement, placement)

    def _layer_lead_override_from_controls(
        self, side: str
    ) -> Optional[LeadOverride]:
        prefix = f"layer_{side}"
        enabled_data = getattr(self, f"cmb_{prefix}_enabled").currentData()
        if enabled_data is None:
            enabled = None
        elif enabled_data in (True, "true", 1):
            enabled = True
        else:
            enabled = False
        type_data = getattr(self, f"cmb_{prefix}_type").currentData()
        lead_type = (
            LeadType(str(type_data)) if type_data is not None else None
        )
        override = LeadOverride(enabled=enabled, type=lead_type)
        for field in ("length", "radius", "angle", "sweep"):
            spin = getattr(self, f"spin_{prefix}_{field}", None)
            if spin is None:
                continue
            if getattr(self, f"chk_{prefix}_use_{field}").isChecked():
                setattr(override, field, float(spin.value()))
        return None if override.is_empty() else override

    def _layer_defaults_from_controls(self) -> LayerDefaults:
        lead_in = self._layer_lead_override_from_controls("in")
        lead_out = self._layer_lead_override_from_controls("out")
        style_data = self.cmb_layer_cut_style.currentData()
        cut_style = None
        if style_data is not None:
            try:
                style = CutStyle(str(style_data))
            except ValueError:
                style = CutStyle.NORMAL
            if style is CutStyle.PERFORATE:
                placement_data = self.cmb_layer_perforate_placement.currentData()
                placement = (
                    PerforatePlacement(str(placement_data))
                    if placement_data is not None
                    else PerforatePlacement.CENTER
                )
                cut_style = CutStyleOverride(
                    style=CutStyle.PERFORATE,
                    perforate=PerforateSettings(
                        cut_size=self.spin_layer_perforate_cut_size.value(),
                        cut_count=0,
                        placement=placement,
                    ),
                )
            else:
                cut_style = CutStyleOverride(style=style)
        return LayerDefaults(
            lead_in=lead_in, lead_out=lead_out, cut_style=cut_style
        )

    def _on_layer_default_control_changed(self, *_args) -> None:
        if (
            self._updating
            or self.state.model is None
            or self._selected_layer_name is None
        ):
            return
        style_data = self.cmb_layer_cut_style.currentData()
        style = (
            CutStyle(str(style_data))
            if style_data is not None
            else CutStyle.NORMAL
        )
        self.layer_cut_style_stack.setCurrentIndex(
            1 if style is CutStyle.PERFORATE else 0
        )
        self._sync_layer_default_spin_enabled()
        defaults = self._layer_defaults_from_controls()
        self.state.set_layer_defaults(self._selected_layer_name, defaults)
        self._refresh_view_and_status()

    def _sync_layer_default_spin_enabled(self) -> None:
        for side in ("in", "out"):
            prefix = f"layer_{side}"
            for field in ("length", "radius", "angle", "sweep"):
                spin = getattr(self, f"spin_{prefix}_{field}", None)
                if spin is None:
                    continue
                check = getattr(self, f"chk_{prefix}_use_{field}")
                spin.setEnabled(check.isChecked())

    def _refresh_lead_defaults(self) -> None:
        settings = self.state.settings.lead_settings
        self.chk_lead_in.setChecked(settings.lead_in_enabled)
        self._set_combo_data(self.cmb_lead_in_type, settings.lead_in_type)
        self._set_combo_data(self.cmb_lead_out_type, settings.lead_out_type)
        self.chk_lead_out.setChecked(settings.lead_out_enabled)
        self.spin_lead_in_length.setValue(settings.lead_in_length)
        self.spin_lead_in_radius.setValue(settings.lead_in_radius)
        self.spin_lead_in_angle.setValue(settings.lead_in_angle)
        self.spin_lead_in_sweep.setValue(settings.lead_in_sweep)
        self.spin_lead_out_length.setValue(settings.lead_out_length)
        self.spin_lead_out_radius.setValue(settings.lead_out_radius)
        self.spin_lead_out_sweep.setValue(settings.lead_out_sweep)
        self.spin_overburn_length.setValue(settings.overburn_length)
        unit = self._unit_label()
        self.spin_tab_width.setValue(self.state.settings.tab_width)
        for spin in (
            self.spin_lead_in_length,
            self.spin_lead_in_radius,
            self.spin_lead_out_length,
            self.spin_lead_out_radius,
            self.spin_overburn_length,
            self.spin_tab_width,
        ):
            spin.setSuffix(f" {unit}")
        for spin in (self.spin_lead_in_angle, self.spin_lead_in_sweep, self.spin_lead_out_sweep):
            spin.setSuffix(" deg")

    # -- Selected contour / multi-select controls ----------------------------

    def _selected_ids(self) -> list[str]:
        if self.state.model is None:
            return []
        ids = [
            cid for cid in self.state.selected_contour_ids
            if self.state.contour(cid) is not None
        ]
        if not ids and self.state.selected_contour_id is not None:
            if self.state.contour(self.state.selected_contour_id) is not None:
                ids = [self.state.selected_contour_id]
        return ids

    def _clear_selection_ui_state(self) -> None:
        self._staged_fields = set()
        self._mixed_fields = set()
        self.btn_apply_selected.setEnabled(False)

    @staticmethod
    def _values_equal(a, b) -> bool:
        numeric = (int, float)
        if (
            isinstance(a, numeric)
            and isinstance(b, numeric)
            and not isinstance(a, bool)
            and not isinstance(b, bool)
        ):
            return abs(float(a) - float(b)) <= 1e-9
        return a == b

    def _default_lead_value(self, side: str, field: str):
        settings = self.state.settings.lead_settings
        if side == "in":
            return {
                "length": settings.lead_in_length,
                "radius": settings.lead_in_radius,
                "angle": settings.lead_in_angle,
                "sweep": settings.lead_in_sweep,
            }.get(field, 0.0)
        return {
            "length": settings.lead_out_length,
            "radius": settings.lead_out_radius,
            "sweep": settings.lead_out_sweep,
        }.get(field, 0.0)

    def _field_value(self, contour_id: str, key: str):
        override = self.state.current_override(contour_id)
        contour = self.state.contour(contour_id)
        if key == "ignored":
            return bool(override.ignored)
        if key == "cut_style":
            return (
                override.cut_style.style
                if override.cut_style is not None
                else None
            )
        if key in ("perf_cut_size", "perf_cut_count", "perf_placement"):
            effective = self.state.effective_cut_style(contour_id)
            if (
                effective.style is CutStyle.PERFORATE
                and (contour is None or not contour.closed)
            ):
                settings = effective.perforate
                if key == "perf_cut_size":
                    return settings.cut_size
                if key == "perf_placement":
                    return settings.placement
                if (
                    override.cut_style is not None
                    and override.cut_style.style is CutStyle.PERFORATE
                ):
                    return override.cut_style.perforate.cut_count
                layout = self.state.perforation_layouts.get(contour_id)
                if layout is not None:
                    return layout.count
                return settings.cut_count
            defaults = self.state.default_perforate_settings(contour_id)
            if defaults is None:
                if key == "perf_placement":
                    return PerforatePlacement.CENTER
                if key == "perf_cut_size":
                    unit = 25.4 if not self.state.metric else 1.0
                    return 20.0 / unit
                return 0
            if key == "perf_cut_size":
                return defaults.cut_size
            if key == "perf_cut_count":
                return defaults.cut_count
            return defaults.placement
        side, field = key.split("_", 1)
        lead_override = (
            override.lead_in if side == "in" else override.lead_out
        ) or LeadOverride()
        if field.startswith("use_"):
            return getattr(lead_override, field[4:]) is not None
        return getattr(lead_override, field)

    @staticmethod
    def _set_combo_with_mixed(combo, mixed: bool, value) -> None:
        mixed_index = combo.findData(MIXED_VALUE)
        if mixed:
            if mixed_index < 0:
                combo.insertItem(0, MIXED_TEXT, MIXED_VALUE)
            combo.setCurrentIndex(combo.findData(MIXED_VALUE))
        else:
            if mixed_index >= 0:
                combo.removeItem(mixed_index)
            DxfWorkspace._set_combo_data(combo, value)

    @staticmethod
    def _set_checkbox_with_mixed(checkbox: QCheckBox, mixed: bool, checked: bool) -> None:
        if mixed:
            checkbox.setTristate(True)
            checkbox.setCheckState(Qt.CheckState.PartiallyChecked)
        else:
            checkbox.setTristate(False)
            checkbox.setCheckState(
                Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
            )

    def _reset_mixed_controls(self) -> None:
        combos = [self.cmb_cut_style, self.cmb_perforate_placement]
        for controls in self._override_controls.values():
            combos.extend(
                widget for widget in controls.values()
                if isinstance(widget, QComboBox)
            )
        for combo in combos:
            index = combo.findData(MIXED_VALUE)
            if index >= 0:
                combo.removeItem(index)
        self._set_checkbox_with_mixed(self.chk_ignore_contour, False, False)
        for controls in self._override_controls.values():
            for field in ("length", "radius", "angle", "sweep"):
                if "use_" + field in controls:
                    self._set_checkbox_with_mixed(
                        controls["use_" + field], False, False
                    )

    def _effective_cut_style_for_contour(self, contour_id: str) -> CutStyle:
        effective = self.state.effective_cut_style(contour_id)
        contour = self.state.contour(contour_id)
        if (
            contour is not None
            and contour.closed
            and effective.style is CutStyle.PERFORATE
        ):
            return CutStyle.NORMAL
        return effective.style

    def _layer_info_for_contour(self, contour_id: str):
        contour = self.state.contour(contour_id)
        if contour is None or self.state.model is None:
            return None
        for layer in self.state.model.layers:
            if layer.name == contour.layer:
                return layer
        return None

    @staticmethod
    def _style_label(style: CutStyle) -> str:
        if style is CutStyle.PERFORATE:
            return "Perforate"
        return "Normal Cut"

    @staticmethod
    def _has_lead_override(override: ContourOverride, side: str) -> bool:
        lead = getattr(override, f"lead_{side}", None)
        return lead is not None and not lead.is_empty()

    def _update_override_status(self, ids: list[str]) -> None:
        if len(ids) == 1:
            contour_id = ids[0]
            override = self.state.current_override(contour_id)
            layer = self._layer_info_for_contour(contour_id)
            for side, widget in (
                ("in", self.lbl_lead_in_status),
                ("out", self.lbl_lead_out_status),
            ):
                if self._has_lead_override(override, side):
                    text = (
                        "Contour override active. Use defaults to inherit "
                        "layer/global settings."
                    )
                else:
                    layer_lead = (
                        getattr(layer.defaults, f"lead_{side}", None)
                        if layer is not None
                        else None
                    )
                    if layer_lead is not None and not layer_lead.is_empty():
                        text = "Inheriting layer lead defaults."
                    else:
                        text = "Inheriting global lead defaults."
                if (
                    self._effective_cut_style_for_contour(contour_id)
                    is CutStyle.PERFORATE
                ):
                    text += " Leads are suppressed while Perforate is active."
                widget.setText(text)
            if override.cut_style is not None:
                text = (
                    "Contour override active "
                    f"({self._style_label(override.cut_style.style)})."
                )
            elif layer is not None and layer.defaults.cut_style is not None:
                text = (
                    "Inheriting layer cut style "
                    f"({self._style_label(layer.defaults.cut_style.style)})."
                )
            else:
                text = "Inheriting global cut style (Normal Cut)."
            self.lbl_cut_style_status.setText(text)
            return

        for side, widget in (
            ("in", self.lbl_lead_in_status),
            ("out", self.lbl_lead_out_status),
        ):
            count = sum(
                1
                for contour_id in ids
                if self._has_lead_override(
                    self.state.current_override(contour_id), side
                )
            )
            if count == 0:
                text = "Inheriting layer/global lead defaults."
            elif count == len(ids):
                text = "Contour lead overrides active."
            else:
                text = "Mixed override state."
            widget.setText(text)
        style_count = sum(
            1
            for contour_id in ids
            if self.state.current_override(contour_id).cut_style is not None
        )
        if style_count == 0:
            text = "Inheriting layer/global cut style defaults."
        elif style_count == len(ids):
            text = "Contour cut style overrides active."
        else:
            text = "Mixed cut style override state."
        self.lbl_cut_style_status.setText(text)

    def _refresh_tab_controls(self, ids: list[str]) -> None:
        unit = self._unit_label()
        self.lbl_tab_width_info.setText(
            f"Tab width: {self.state.settings.tab_width:g} {unit} "
            "(change in Lead Defaults)"
        )
        if not ids:
            self.lbl_tabs_count.setText("0 tabs")
            self.chk_tabs_leads.blockSignals(True)
            self.chk_tabs_leads.setChecked(False)
            self.chk_tabs_leads.setEnabled(False)
            self.chk_tabs_leads.blockSignals(False)
            self.btn_remove_last_tab.setEnabled(False)
            self.btn_clear_tabs.setEnabled(False)
            return
        primary_id = self.state.selected_contour_id
        if primary_id not in ids:
            primary_id = ids[-1]
        override = self.state.current_override(primary_id)
        tabs = override.tabs
        count = len(tabs)
        self.lbl_tabs_count.setText("1 tab" if count == 1 else f"{count} tabs")
        contour = self.state.contour(primary_id)
        can_have_tabs = bool(contour is not None and contour.closed)
        self.chk_tabs_leads.blockSignals(True)
        self.chk_tabs_leads.setChecked(bool(override.tab_leads))
        self.chk_tabs_leads.setEnabled(can_have_tabs and count > 0)
        self.chk_tabs_leads.blockSignals(False)
        self.btn_remove_last_tab.setEnabled(bool(tabs))
        self.btn_clear_tabs.setEnabled(
            any(self.state.current_override(cid).tabs for cid in ids)
        )

    def _refresh_selected(self) -> None:
        ids = self._selected_ids()
        if not ids:
            self.selected_group.setEnabled(False)
            self.selected_label.setText("Click a contour in the view")
            self.lbl_lead_in_status.setText("Select a contour to edit overrides.")
            self.lbl_lead_out_status.setText("Select a contour to edit overrides.")
            self.lbl_cut_style_status.setText("Select a contour to edit overrides.")
            self._refresh_tab_controls([])
            self._clear_selection_ui_state()
            self._reset_mixed_controls()
            return
        self.selected_group.setEnabled(True)
        primary_id = self.state.selected_contour_id
        if primary_id not in ids:
            primary_id = ids[-1]
        contour = self.state.contour(primary_id)
        if len(ids) == 1:
            role = self.state.current_override(primary_id).role or contour.role
            self.selected_label.setText(
                f"{contour.id} [{contour.layer}] depth={contour.depth} role={role.value}"
            )
        else:
            self.selected_label.setText(f"{len(ids)} contours selected")

        lead_keys = []
        for side, fields in (
            ("in", ("enabled", "type", "use_length", "length", "use_radius", "radius", "use_angle", "angle", "use_sweep", "sweep")),
            ("out", ("enabled", "type", "use_length", "length", "use_radius", "radius", "use_sweep", "sweep")),
        ):
            lead_keys.extend(f"{side}_{field}" for field in fields)
        keys = ["ignored", "cut_style", "perf_cut_size", "perf_cut_count", "perf_placement"] + lead_keys
        self._mixed_fields = set()
        for key in keys:
            values = [self._field_value(cid, key) for cid in ids]
            if any(
                not self._values_equal(values[0], value) for value in values[1:]
            ):
                self._mixed_fields.add(key)

        self.btn_flip.setEnabled(any(
            self.state.contour(cid).closed for cid in ids
        ))

        if "ignored" not in self._staged_fields:
            mixed = "ignored" in self._mixed_fields
            self._set_checkbox_with_mixed(
                self.chk_ignore_contour,
                mixed,
                False if mixed else self._field_value(primary_id, "ignored"),
            )

        unit = self._unit_label()
        for side in ("in", "out"):
            controls = self._override_controls[side]
            # enabled and type combos
            for field in ("enabled", "type"):
                key = f"{side}_{field}"
                if key not in self._staged_fields:
                    mixed = key in self._mixed_fields
                    value = self._field_value(primary_id, key)
                    self._set_combo_with_mixed(
                        controls[field], mixed, None if mixed else value
                    )
            for field in ("length", "radius", "angle", "sweep"):
                if field not in controls:
                    continue
                use_key = f"{side}_use_{field}"
                value_key = f"{side}_{field}"
                if use_key not in self._staged_fields:
                    use_mixed = use_key in self._mixed_fields
                    use_value = bool(self._field_value(primary_id, use_key))
                    self._set_checkbox_with_mixed(
                        controls["use_" + field],
                        use_mixed,
                        False if use_mixed else use_value,
                    )
                mixed = value_key in self._mixed_fields
                value = self._field_value(primary_id, value_key)
                if value is None:
                    value = self._default_lead_value(side, field)
                base_suffix = (
                    f" {unit}" if field in ("length", "radius") else " deg"
                )
                controls[field].setSuffix(
                    f"{base_suffix} (mixed)" if mixed else base_suffix
                )
                controls[field].setEnabled(
                    controls["use_" + field].checkState()
                    != Qt.CheckState.Unchecked
                )
                if value_key not in self._staged_fields:
                    controls[field].setValue(float(value))

        # Cut style controls
        combo_model = self.cmb_cut_style.model()
        any_open = any(not self.state.contour(cid).closed for cid in ids)
        if hasattr(combo_model, "item"):
            for index in range(self.cmb_cut_style.count()):
                data = self.cmb_cut_style.itemData(index)
                item = combo_model.item(index)
                if item is None:
                    continue
                if data == CutStyle.PERFORATE.value:
                    item.setEnabled(any_open)
                elif data == "tabs":
                    item.setEnabled(False)
        style_mixed = "cut_style" in self._mixed_fields
        if "cut_style" not in self._staged_fields:
            self._set_combo_with_mixed(
                self.cmb_cut_style,
                style_mixed,
                None if style_mixed else self._field_value(primary_id, "cut_style"),
            )
        any_perforate = any(
            self._effective_cut_style_for_contour(cid) is CutStyle.PERFORATE
            for cid in ids
        )
        self.cut_style_stack.setCurrentIndex(
            1 if (style_mixed or any_perforate) else 0
        )

        for key, spin, suffix in (
            ("perf_cut_size", self.spin_perforate_cut_size, f" {unit}"),
            ("perf_cut_count", self.spin_perforate_count, ""),
        ):
            mixed = key in self._mixed_fields
            value = self._field_value(primary_id, key)
            spin.setSuffix(f"{suffix} (mixed)" if mixed else suffix)
            if key not in self._staged_fields:
                spin.setValue(int(value) if key == "perf_cut_count" else float(value))
        if "perf_placement" not in self._staged_fields:
            mixed = "perf_placement" in self._mixed_fields
            value = self._field_value(primary_id, "perf_placement")
            self._set_combo_with_mixed(
                self.cmb_perforate_placement, mixed, None if mixed else value
            )
        layout = self.state.perforation_layouts.get(primary_id)
        if layout is not None:
            self.lbl_perforate_gap.setText(f"{layout.gap:.3f} {unit}")
        elif any_perforate or style_mixed:
            self.lbl_perforate_gap.setText("Mixed")
        else:
            self.lbl_perforate_gap.setText("-")
        self._update_override_status(ids)
        self._refresh_tab_controls(ids)
        self.btn_apply_selected.setEnabled(bool(self._staged_fields))

    def _widget_field_value(self, key: str):
        if key == "ignored":
            state = self.chk_ignore_contour.checkState()
            if state == Qt.CheckState.PartiallyChecked:
                return _NO_CHANGE
            return state == Qt.CheckState.Checked
        if key == "cut_style":
            data = self.cmb_cut_style.currentData()
            if data == MIXED_VALUE:
                return _NO_CHANGE
            if data is None:
                return None
            try:
                return CutStyle(str(data))
            except ValueError:
                return _NO_CHANGE
        if key == "perf_cut_size":
            return float(self.spin_perforate_cut_size.value())
        if key == "perf_cut_count":
            return int(self.spin_perforate_count.value())
        if key == "perf_placement":
            data = self.cmb_perforate_placement.currentData()
            if data == MIXED_VALUE or data is None:
                return _NO_CHANGE
            try:
                return PerforatePlacement(str(data))
            except ValueError:
                return _NO_CHANGE
        side, field = key.split("_", 1)
        controls = self._override_controls[side]
        if field == "enabled":
            data = controls["enabled"].currentData()
            if data == MIXED_VALUE:
                return _NO_CHANGE
            if data is None:
                return None
            if data in (True, "true", 1):
                return True
            if data in (False, "false", 0):
                return False
            return None
        if field == "type":
            data = controls["type"].currentData()
            if data == MIXED_VALUE:
                return _NO_CHANGE
            if data is None:
                return None
            return LeadType(str(data))
        if field.startswith("use_"):
            check = controls[field].checkState()
            if check == Qt.CheckState.PartiallyChecked:
                return _NO_CHANGE
            return check == Qt.CheckState.Checked
        return float(controls[field].value())

    def _apply_field_to_override(
        self,
        contour_id: str,
        override: ContourOverride,
        key: str,
        value,
        warnings: list,
    ) -> None:
        contour = self.state.contour(contour_id)
        if key == "ignored":
            override.ignored = bool(value)
            return
        if key == "cut_style":
            if value is None:
                override.cut_style = None
                return
            style = value
            if style is CutStyle.NORMAL:
                override.cut_style = CutStyleOverride(style=CutStyle.NORMAL)
                return
            if style is CutStyle.PERFORATE:
                if contour is None or contour.closed:
                    warnings.append(
                        DxfWarning(
                            "perforation_closed",
                            "Perforation applies only to open contours; skipped",
                            layer=contour.layer if contour is not None else None,
                            contour_id=contour_id,
                        )
                    )
                    return
                effective = self.state.effective_cut_style(contour_id)
                if effective.style is CutStyle.PERFORATE:
                    settings = copy.deepcopy(effective.perforate)
                    if settings.cut_count <= 0 and contour is not None:
                        settings.cut_count = default_cut_count(
                            segments_length(contour.segments),
                            settings.cut_size,
                            settings.placement,
                        )
                else:
                    settings = self.state.default_perforate_settings(contour_id)
                    settings = (
                        copy.deepcopy(settings)
                        if settings is not None
                        else PerforateSettings()
                    )
                override.cut_style = CutStyleOverride(
                    style=CutStyle.PERFORATE, perforate=settings
                )
            return
        if key in ("perf_cut_size", "perf_cut_count", "perf_placement"):
            if contour is None or contour.closed:
                return
            effective = self.state.effective_cut_style(contour_id)
            if effective.style is not CutStyle.PERFORATE:
                return
            current = override.cut_style
            if current is not None and current.style is CutStyle.PERFORATE:
                settings = copy.deepcopy(current.perforate)
            else:
                settings = copy.deepcopy(effective.perforate)
                layout = self.state.perforation_layouts.get(contour_id)
                if layout is not None:
                    settings.cut_count = layout.count
            if key == "perf_cut_size":
                settings.cut_size = float(value)
            elif key == "perf_cut_count":
                settings.cut_count = int(value)
            else:
                settings.placement = value
            override.cut_style = CutStyleOverride(
                style=CutStyle.PERFORATE, perforate=settings
            )
            return
        side, field = key.split("_", 1)
        controls = self._override_controls[side]
        lead_override = (
            override.lead_in if side == "in" else override.lead_out
        )
        if lead_override is None:
            lead_override = LeadOverride()
        if field == "enabled":
            lead_override.enabled = value
        elif field == "type":
            lead_override.type = value
        elif field.startswith("use_"):
            attr = field[4:]
            if value:
                setattr(
                    lead_override,
                    attr,
                    float(controls[attr].value()),
                )
            else:
                setattr(lead_override, attr, None)
        else:
            if (
                controls["use_" + field].checkState()
                != Qt.CheckState.Unchecked
            ):
                setattr(lead_override, field, float(value))
        if side == "in":
            override.lead_in = None if lead_override.is_empty() else lead_override
        else:
            override.lead_out = None if lead_override.is_empty() else lead_override

    def _sync_override_spin_enabled(self, key: str) -> None:
        if not (key.startswith("in_use_") or key.startswith("out_use_")):
            return
        side, field = key.split("_", 1)
        attr = field[4:]
        controls = self._override_controls[side]
        spin = controls.get(attr)
        if spin is None:
            return
        use_widget = controls.get("use_" + attr)
        if use_widget is not None:
            spin.setEnabled(
                use_widget.checkState() != Qt.CheckState.Unchecked
            )

    def _apply_field_values(
        self, ids: list[str], values: dict, clear_staged: bool = True
    ) -> None:
        warnings: list[DxfWarning] = []
        updates: dict[str, ContourOverride] = {}
        changed = False
        ordered_keys = sorted(
            values.keys(),
            key=lambda item: (0 if "_use_" in item else 1, item),
        )
        for contour_id in ids:
            current = self.state.current_override(contour_id)
            new_override = copy.deepcopy(current)
            for key in ordered_keys:
                value = values[key]
                if value is _NO_CHANGE:
                    continue
                self._apply_field_to_override(
                    contour_id, new_override, key, value, warnings
                )
            if new_override != current:
                changed = True
            updates[contour_id] = new_override
        if clear_staged:
            self._staged_fields.clear()
            self.btn_apply_selected.setEnabled(False)
        if not changed and not warnings:
            if clear_staged:
                self._refresh_view_and_status()
            return
        self.state.apply_overrides(updates, warnings=warnings)
        self._refresh_view_and_status()

    def _apply_staged_fields(self) -> None:
        ids = self._selected_ids()
        if not ids or not self._staged_fields:
            return
        values = {}
        for key in self._staged_fields:
            value = self._widget_field_value(key)
            if value is not _NO_CHANGE:
                values[key] = value
        if not values:
            return
        self._apply_field_values(ids, values)

    def _on_override_control_changed(self, *_args) -> None:
        if self._updating or self.state.model is None:
            return
        ids = self._selected_ids()
        if not ids:
            return
        sender = self.sender()
        key = self._control_key_map.get(sender)
        if key is None:
            return
        if isinstance(sender, QComboBox) and sender.currentData() == MIXED_VALUE:
            return
        if key in self._mixed_fields:
            self._staged_fields.add(key)
            self._sync_override_spin_enabled(key)
            self.btn_apply_selected.setEnabled(True)
            return
        value = self._widget_field_value(key)
        if value is _NO_CHANGE:
            return
        self._apply_field_values(ids, {key: value}, clear_staged=False)

    def _refresh_placement(self) -> None:
        placement = self.state.placement
        button = self._placement_buttons.get(placement.mode)
        if button is not None:
            button.setChecked(True)
        self.placement_custom_group.setEnabled(
            placement.mode is PlacementMode.CUSTOM_OFFSET
        )
        self.spin_origin_offset_x.setValue(placement.offset_x)
        self.spin_origin_offset_y.setValue(placement.offset_y)
        unit = self._unit_label()
        self.spin_origin_offset_x.setSuffix(f" {unit}")
        self.spin_origin_offset_y.setSuffix(f" {unit}")
        bbox = self.state.placement_bbox
        if bbox is None:
            self.lbl_placement_bbox.setText("No cut geometry")
        else:
            min_x, min_y, max_x, max_y = bbox
            self.lbl_placement_bbox.setText(
                f"X {min_x:.3f} to {max_x:.3f}, "
                f"Y {min_y:.3f} to {max_y:.3f} {unit}"
            )
        dx, dy = self.state.placement_offset
        self.lbl_placement_translation.setText(
            f"dX {dx:.3f}, dY {dy:.3f} {unit}"
        )
        marker = self.state.origin_marker
        if marker is None:
            self.lbl_placement_origin.setText("-")
        else:
            self.lbl_placement_origin.setText(
                f"({marker.x:.3f}, {marker.y:.3f}) {unit}"
            )

    def _on_placement_control_changed(self, *_args) -> None:
        if self._updating or self.state.model is None:
            return
        sender = self.sender()
        if sender is not None and hasattr(sender, "isChecked") and not sender.isChecked():
            return
        mode = PlacementMode.DXF_ORIGIN
        for candidate, button in self._placement_buttons.items():
            if button.isChecked():
                mode = candidate
                break
        placement = Placement(
            mode=mode,
            offset_x=self.spin_origin_offset_x.value(),
            offset_y=self.spin_origin_offset_y.value(),
        )
        self.state.set_placement(placement)
        self._refresh_view_and_status()

    def _reset_placement(self) -> None:
        if self.state.model is None:
            return
        self.state.set_placement(Placement())
        self._refresh_view_and_status()

    def _cut_order_conflicts(self) -> list[DxfWarning]:
        return [
            warning
            for warning in self.state.all_warnings()
            if warning.code == "layer_order_containment"
        ]

    def _refresh_warnings(self) -> None:
        self.warning_list.clear()
        conflicts: list[str] = []
        for warning in self.state.all_warnings():
            item = QListWidgetItem(f"[{warning.code}] {warning.message}")
            item.setData(Qt.ItemDataRole.UserRole, (warning.contour_id, warning.point))
            if warning.code == "layer_order_containment":
                font = item.font()
                font.setBold(True)
                item.setFont(font)
                conflicts.append(warning.message)
            self.warning_list.addItem(item)
        if conflicts:
            self.lbl_cut_order_warning.setText(
                "⚠ CUT ORDER CONFLICT WARNING\n" + "\n".join(conflicts)
            )
            self.lbl_cut_order_warning.setVisible(True)
        else:
            self.lbl_cut_order_warning.setText("")
            self.lbl_cut_order_warning.setVisible(False)

    def _refresh_buttons(self) -> None:
        has_model = self.state.model is not None
        self.btn_generate.setEnabled(has_model)
        self.btn_export.setEnabled(has_model)
        self.btn_reset_leads.setEnabled(has_model)
        self.btn_place_tabs.setEnabled(has_model)
        if not has_model and self.btn_place_tabs.isChecked():
            self.btn_place_tabs.setChecked(False)
        self.btn_undo.setEnabled(self.state.undo_available())
        self.btn_redo.setEnabled(self.state.redo_available())
        if not has_model:
            self.status_label.setText("No DXF loaded")
            return
        model = self.state.model
        cuts = len(self.state.toolpath.cuts)
        text = (
            f"{Path(model.source_path).name} | {self._unit_label()} | "
            f"kerf {self.state.process.kerf:g} | {cuts} cuts"
        )
        if self.state.sidecar_error:
            text += " | sidecar write failed"
        if self._cut_order_conflicts():
            text += " | CUT ORDER CONFLICT"
        self.status_label.setText(text)

    @staticmethod
    def _set_combo_data(combo: QComboBox, value) -> None:
        data = value.value if hasattr(value, "value") else value
        index = combo.findData(data)
        if index >= 0:
            combo.setCurrentIndex(index)

    # -- Actions --------------------------------------------------------------

    def _current_process(self):
        if self.service is not None:
            try:
                return self.service.get_active_process()
            except Exception:
                pass
        return self.state.process

    def _bind_dxf_dialog(self):
        try:
            import qtpyvcp

            dialog = getattr(qtpyvcp, "DIALOGS", {}).get("dxf_open")
        except Exception:
            dialog = None
        if dialog is None:
            return None
        view = dialog.findChild(MkDxfFileTableView)
        if view is None:
            return None
        if self._dxf_open_dialog is not dialog:
            view.fileSelected.connect(self._load_dxf)
        self._dxf_open_dialog = dialog
        self._dxf_file_view = view
        return dialog

    def _open_dxf(self) -> None:
        dialog = self._bind_dxf_dialog()
        if dialog is not None:
            if (
                self._dxf_file_view is not None
                and self.state.source_path
            ):
                directory = os.path.dirname(self.state.source_path)
                if directory:
                    self._dxf_file_view.setCurrentDirectory(directory)
            from qtpyvcp.widgets.dialogs import showDialog

            showDialog("dxf_open")
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open DXF",
            "",
            "DXF files (*.dxf *.DXF);;All files (*)",
        )
        if path:
            self._load_dxf(path)

    def _load_dxf(self, path: str, source_units: Optional[str] = None) -> None:
        process = self._current_process()
        result = self.state.load_file(
            path,
            metric=process.metric,
            source_units=source_units,
            process=process,
        )
        if result.requires_units:
            choice, ok = QInputDialog.getItem(
                self,
                "DXF units",
                "Select the drawing units:",
                ["mm", "inch"],
                0,
                False,
            )
            if ok:
                self._load_dxf(path, source_units=choice)
            return
        if result.error or result.model is None:
            QMessageBox.warning(self, "DXF import failed", result.error or "Unknown error")
            return
        if self.btn_multi_select.isChecked():
            self.btn_multi_select.setChecked(False)
        if self.btn_place_tabs.isChecked():
            self.btn_place_tabs.setChecked(False)
        self.view.set_multi_select(False)
        self.view.set_tab_placement(False)
        self._clear_selection_ui_state()
        self._refresh_all(fit=True)

    def _sync_process(self) -> None:
        if self.state.model is None:
            return
        process = self._current_process()
        if self.state.set_process(process, regenerate=True):
            self._refresh_view_and_status()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_process()

    def _on_layer_operation_changed(
        self, layer_name: str, index: int, combo=None
    ) -> None:
        if self._updating:
            return
        if combo is None:
            combo = self.sender()
        if combo is None:
            return
        operation = combo.itemData(index)
        if operation is None:
            return
        try:
            operation = Operation(str(operation))
        except ValueError:
            return
        self.state.set_layer_operation(layer_name, operation)
        checkbox = self._layer_no_kerf_checks.get(layer_name)
        if checkbox is not None:
            checkbox.setEnabled(operation is Operation.CUT)
        self._refresh_view_and_status()

    def _on_layer_no_kerf_changed(self, layer_name: str, checked: bool) -> None:
        if self._updating:
            return
        self.state.set_layer_no_kerf(layer_name, bool(checked))
        self._refresh_view_and_status()

    def _lead_settings_from_widgets(self) -> LeadSettings:
        lead_in_data = self.cmb_lead_in_type.currentData()
        lead_out_data = self.cmb_lead_out_type.currentData()
        lead_in_type = LeadType(lead_in_data) if lead_in_data else LeadType.LINE_TANGENT
        lead_out_type = LeadType(lead_out_data) if lead_out_data else LeadType.NONE
        return LeadSettings(
            lead_in_enabled=self.chk_lead_in.isChecked(),
            lead_in_type=lead_in_type,
            lead_in_length=self.spin_lead_in_length.value(),
            lead_in_radius=self.spin_lead_in_radius.value(),
            lead_in_angle=self.spin_lead_in_angle.value(),
            lead_in_sweep=self.spin_lead_in_sweep.value(),
            lead_out_enabled=self.chk_lead_out.isChecked(),
            lead_out_type=lead_out_type,
            lead_out_length=self.spin_lead_out_length.value(),
            lead_out_radius=self.spin_lead_out_radius.value(),
            lead_out_sweep=self.spin_lead_out_sweep.value(),
            overburn_length=self.spin_overburn_length.value(),
        )

    def _on_lead_defaults_changed(self, *_args) -> None:
        if self._updating or self.state.model is None:
            return
        self.state.set_lead_settings(self._lead_settings_from_widgets())
        self._refresh_view_and_status()

    def _on_tab_width_changed(self, value: float) -> None:
        if self._updating or self.state.model is None:
            return
        self.state.set_tab_width(float(value))
        self._refresh_view_and_status()

    def _on_place_tabs_toggled(self, checked: bool) -> None:
        if checked and self.btn_multi_select.isChecked():
            self.btn_multi_select.setChecked(False)
        self.view.set_tab_placement(bool(checked))

    def _on_tab_placed(self, contour_id: str, fraction: float) -> None:
        if self.state.model is None:
            return
        contour = self.state.contour(contour_id)
        self.state.select_contour(contour_id)
        if contour is None or not contour.closed:
            self.state.ui_warnings = [
                DxfWarning(
                    "tabs_open_contour",
                    "Tabs apply only to closed contours; ignored",
                    layer=contour.layer if contour is not None else None,
                    contour_id=contour_id,
                )
            ]
            self._refresh_view_and_status()
            return
        self.state.add_tab(contour_id, fraction)
        self._clear_selection_ui_state()
        self._refresh_all(fit=False)

    def _on_tab_moved(
        self, contour_id: str, index: int, fraction: float
    ) -> None:
        if self.state.model is None:
            return
        if self.state.move_tab(contour_id, index, fraction):
            self.state.select_contour(contour_id)
            self._clear_selection_ui_state()
            self._refresh_all(fit=False)

    def _on_tab_removed(self, contour_id: str, index: int) -> None:
        if self.state.model is None:
            return
        if self.state.remove_tab(contour_id, index):
            self.state.select_contour(contour_id)
            self._clear_selection_ui_state()
            self._refresh_all(fit=False)

    def _on_tab_leads_toggled(self, checked: bool) -> None:
        if self._updating or self.state.model is None:
            return
        ids = self._selected_ids()
        if not ids:
            return
        self.state.batch_set_tab_leads(ids, bool(checked))
        self._refresh_view_and_status()

    def _on_remove_last_tab(self) -> None:
        ids = self._selected_ids()
        if not ids:
            return
        contour_id = self.state.selected_contour_id
        if contour_id not in ids:
            contour_id = ids[-1]
        tabs = self.state.current_override(contour_id).tabs
        if not tabs:
            return
        self.state.remove_tab(contour_id, len(tabs) - 1)
        self._clear_selection_ui_state()
        self._refresh_all(fit=False)

    def _on_clear_tabs(self) -> None:
        ids = self._selected_ids()
        if not ids:
            return
        self.state.batch_clear_tabs(ids)
        self._clear_selection_ui_state()
        self._refresh_all(fit=False)

    def _on_view_selected(self, contour_id: str) -> None:
        self.state.select_contour(contour_id or None)
        self._clear_selection_ui_state()
        self._updating = True
        try:
            self._refresh_selected()
        finally:
            self._updating = False

    def _on_view_toggled(self, contour_id: str) -> None:
        self.state.toggle_contour_selection(contour_id)
        self._clear_selection_ui_state()
        self._refresh_view_and_status()

    def _on_multi_select_toggled(self, checked: bool) -> None:
        if checked and self.btn_place_tabs.isChecked():
            self.btn_place_tabs.setChecked(False)
        self.view.set_multi_select(checked)

    def _on_anchor_dragged(self, contour_id: str, fraction: float) -> None:
        self.state.set_anchor(contour_id, fraction)
        self._refresh_all(fit=False)

    def _on_warning_clicked(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        contour_id, point = data
        if contour_id:
            self.state.select_contour(contour_id)
            self.view.select_contour(contour_id)
            self._clear_selection_ui_state()
            self._updating = True
            try:
                self._refresh_selected()
            finally:
                self._updating = False
        if point is not None:
            from PySide6.QtCore import QPointF

            self.view.centerOn(QPointF(point[0], -point[1]))

    def _reverse_contour(self) -> None:
        ids = self._selected_ids()
        if not ids:
            return
        self.state.batch_reverse(ids)
        self._clear_selection_ui_state()
        self._refresh_all(fit=False)

    def _flip_contour(self) -> None:
        ids = self._selected_ids()
        if not ids:
            return
        self.state.batch_flip_roles(ids)
        self._clear_selection_ui_state()
        self._refresh_all(fit=False)

    def _reset_contour(self) -> None:
        ids = self._selected_ids()
        if not ids:
            return
        self.state.batch_reset(ids)
        self._clear_selection_ui_state()
        self._refresh_all(fit=False)

    def _reset_override_section(self, section: str) -> None:
        ids = self._selected_ids()
        if not ids:
            return
        self.state.batch_clear_override_section(ids, section)
        self._clear_selection_ui_state()
        self._refresh_all(fit=False)

    def _reset_leads(self) -> None:
        if self.state.model is None:
            return
        self.state.reset_all_leads()
        self._clear_selection_ui_state()
        self._refresh_all(fit=False)

    def _undo(self) -> None:
        if self.state.undo():
            self._clear_selection_ui_state()
            self._refresh_all(fit=False)

    def _redo(self) -> None:
        if self.state.redo():
            self._clear_selection_ui_state()
            self._refresh_all(fit=False)

    def _confirm_cut_order_conflicts(self) -> bool:
        conflicts = self._cut_order_conflicts()
        if not conflicts:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Cut order conflict")
        box.setText(
            "Cut order conflict detected: cutting these layers in the current "
            "order may release the part before internal cuts finish."
        )
        box.setInformativeText("\n\n".join(w.message for w in conflicts))
        continue_button = box.addButton(
            "Continue anyway", QMessageBox.ButtonRole.DestructiveRole
        )
        cancel_button = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel_button)
        box.exec()
        return box.clickedButton() is continue_button

    def _generate(self) -> None:
        if self.state.model is None:
            return
        process = self._current_process()
        self.state.set_process(process, regenerate=True)
        if not self._confirm_cut_order_conflicts():
            return
        try:
            lines = self.state.generate_lines()
        except Exception as exc:
            QMessageBox.warning(self, "DXF generation failed", str(exc))
            return
        if self.service is not None:
            try:
                self.service.load_generated(lines)
            except Exception as exc:
                QMessageBox.warning(self, "Could not load G-code", str(exc))
                return
        self._refresh_view_and_status()

    def _export(self) -> None:
        if self.state.model is None:
            return
        process = self._current_process()
        self.state.set_process(process, regenerate=True)
        if not self._confirm_cut_order_conflicts():
            return
        try:
            lines = self.state.generate_lines()
        except Exception as exc:
            QMessageBox.warning(self, "DXF generation failed", str(exc))
            return
        path = str(export_path_for(self.state.model.source_path))
        try:
            if self.service is not None:
                self.service.export_gcode(lines, path)
            else:
                Path(path).write_text("".join(lines), encoding="utf-8")
        except Exception as exc:
            QMessageBox.warning(
                self, "Could not save G-code", f"{path}: {exc}"
            )
            return
        self._refresh_view_and_status()
        self.status_label.setText(f"Exported {Path(path).name}")
