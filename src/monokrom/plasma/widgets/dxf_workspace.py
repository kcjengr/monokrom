"""DXF workspace tab widget: layer mapping, defaults, warnings, and editor."""
from __future__ import annotations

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
        self.layer_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.layer_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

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
        self.cmb_cut_style.addItem("Normal Cut", CutStyle.NORMAL.value)
        self.cmb_cut_style.addItem("Perforate", CutStyle.PERFORATE.value)
        self.cmb_cut_style.addItem("Tabs", "tabs")
        model = self.cmb_cut_style.model()
        if hasattr(model, "item"):
            tabs_item = model.item(self.cmb_cut_style.count() - 1)
            if tabs_item is not None:
                tabs_item.setEnabled(False)
        self.cmb_perforate_placement.addItem(
            "Center", PerforatePlacement.CENTER.value
        )
        self.cmb_perforate_placement.addItem(
            "Ends", PerforatePlacement.ENDS.value
        )
        self.cmb_cut_style.currentIndexChanged.connect(
            self._on_cut_style_changed
        )
        self.cmb_perforate_placement.currentIndexChanged.connect(
            self._on_perforate_settings_changed
        )
        self.spin_perforate_cut_size.valueChanged.connect(
            self._on_perforate_settings_changed
        )
        self.spin_perforate_count.valueChanged.connect(
            self._on_perforate_settings_changed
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
        self.view.contourSelected.connect(self._on_view_selected)
        self.view.contourToggled.connect(self._on_view_toggled)
        self.view.anchorDragged.connect(self._on_anchor_dragged)
        self.warning_list.itemClicked.connect(self._on_warning_clicked)
        self.chk_ignore_contour.toggled.connect(self._on_contour_override_changed)
        self.btn_reverse.clicked.connect(self._reverse_contour)
        self.btn_flip.clicked.connect(self._flip_contour)
        self.btn_reset_contour.clicked.connect(self._reset_contour)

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
                    widget.toggled.connect(self._on_contour_override_changed)
                elif isinstance(widget, QComboBox):
                    widget.currentIndexChanged.connect(self._on_contour_override_changed)
                else:
                    widget.valueChanged.connect(self._on_contour_override_changed)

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
        self.layer_table.setRowCount(0)
        self._layer_no_kerf_checks = {}
        if model is None:
            return
        self.layer_table.setRowCount(len(model.layers))
        for row, layer in enumerate(model.layers):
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
        for spin in (
            self.spin_lead_in_length,
            self.spin_lead_in_radius,
            self.spin_lead_out_length,
            self.spin_lead_out_radius,
            self.spin_overburn_length,
        ):
            spin.setSuffix(f" {unit}")
        for spin in (self.spin_lead_in_angle, self.spin_lead_in_sweep, self.spin_lead_out_sweep):
            spin.setSuffix(" deg")

    def _refresh_selected(self) -> None:
        contour_id = self.state.selected_contour_id
        contour = self.state.contour(contour_id)
        self.selected_group.setEnabled(contour is not None)
        if contour is None:
            self.selected_label.setText("Click a contour in the view")
            return
        role = self.state.current_override(contour_id).role or contour.role
        self.selected_label.setText(
            f"{contour.id} [{contour.layer}] depth={contour.depth} role={role.value}"
        )
        override = self.state.current_override(contour_id)
        self.chk_ignore_contour.setChecked(override.ignored)
        self.btn_flip.setEnabled(contour.closed)
        for side, lead_override in (
            ("in", override.lead_in),
            ("out", override.lead_out),
        ):
            controls = self._override_controls[side]
            lead_override = lead_override or LeadOverride()
            self._set_combo_data(controls["enabled"], lead_override.enabled)
            self._set_combo_data(controls["type"], lead_override.type)
            for field in ("length", "radius", "angle", "sweep"):
                if field not in controls:
                    continue
                value = getattr(lead_override, field)
                controls["use_" + field].setChecked(value is not None)
                if value is not None:
                    controls[field].setValue(value)
        self._refresh_cut_style_controls(contour)

    def _refresh_cut_style_controls(self, contour) -> None:
        combo_model = self.cmb_cut_style.model()
        if hasattr(combo_model, "item"):
            for index in range(self.cmb_cut_style.count()):
                if self.cmb_cut_style.itemData(index) == CutStyle.PERFORATE.value:
                    item = combo_model.item(index)
                    if item is not None:
                        item.setEnabled(not contour.closed)

        override = self.state.current_override(contour.id)
        cut_style = override.cut_style
        style = cut_style.style if cut_style is not None else CutStyle.NORMAL
        if contour.closed and style is CutStyle.PERFORATE:
            style = CutStyle.NORMAL
        self._set_combo_data(self.cmb_cut_style, style)
        self.cut_style_stack.setCurrentIndex(
            1 if style is CutStyle.PERFORATE else 0
        )
        self.selected_contour_tabs.setTabEnabled(
            0, style is not CutStyle.PERFORATE
        )
        self.selected_contour_tabs.setTabEnabled(
            1, style is not CutStyle.PERFORATE
        )

        if style is CutStyle.PERFORATE and cut_style is not None:
            settings = cut_style.perforate
            cut_size = settings.cut_size
            count = settings.cut_count
            placement = settings.placement
            layout = self.state.perforation_layouts.get(contour.id)
            if layout is None:
                layout = self.state.perforation_preview(
                    contour.id, cut_size, count, placement
                )
        else:
            defaults = self.state.default_perforate_settings(contour.id)
            if defaults is not None:
                cut_size = defaults.cut_size
                count = defaults.cut_count
                placement = defaults.placement
            else:
                unit = 25.4 if not self.state.metric else 1.0
                cut_size = 20.0 / unit
                count = 0
                placement = PerforatePlacement.CENTER
            layout = self.state.perforation_preview(
                contour.id, cut_size, count, placement
            )
        self.spin_perforate_cut_size.setValue(cut_size)
        self.spin_perforate_count.setValue(int(count))
        self._set_combo_data(self.cmb_perforate_placement, placement)
        unit_label = self._unit_label()
        self.spin_perforate_cut_size.setSuffix(f" {unit_label}")
        gap = layout.gap if layout is not None else 0.0
        self.lbl_perforate_gap.setText(f"{gap:.3f} {unit_label}")

    def _on_cut_style_changed(self, *_args) -> None:
        if self._updating or self.state.model is None:
            return
        contour_id = self.state.selected_contour_id
        contour = self.state.contour(contour_id)
        if contour is None:
            return
        style_data = self.cmb_cut_style.currentData()
        try:
            style = CutStyle(str(style_data))
        except ValueError:
            return
        if style is CutStyle.PERFORATE:
            if contour.closed:
                return
            current = self.state.current_override(contour_id).cut_style
            if current is not None and current.style is CutStyle.PERFORATE:
                settings = current.perforate
            else:
                settings = self.state.default_perforate_settings(contour_id)
                if settings is None:
                    return
            self.state.set_cut_style(
                contour_id,
                CutStyleOverride(
                    style=CutStyle.PERFORATE,
                    perforate=PerforateSettings(
                        cut_size=settings.cut_size,
                        cut_count=settings.cut_count,
                        placement=settings.placement,
                    ),
                ),
            )
        else:
            self.state.set_cut_style(contour_id, None)
        self._refresh_view_and_status()

    def _on_perforate_settings_changed(self, *_args) -> None:
        if self._updating or self.state.model is None:
            return
        contour_id = self.state.selected_contour_id
        if contour_id is None:
            return
        if self.cmb_cut_style.currentData() != CutStyle.PERFORATE.value:
            return
        placement_data = self.cmb_perforate_placement.currentData()
        try:
            placement = PerforatePlacement(str(placement_data))
        except ValueError:
            placement = PerforatePlacement.CENTER
        self.state.set_perforate_settings(
            contour_id,
            PerforateSettings(
                cut_size=self.spin_perforate_cut_size.value(),
                cut_count=self.spin_perforate_count.value(),
                placement=placement,
            ),
        )
        self._refresh_view_and_status()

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

    def _refresh_warnings(self) -> None:
        self.warning_list.clear()
        for warning in self.state.all_warnings():
            item = QListWidgetItem(f"[{warning.code}] {warning.message}")
            item.setData(Qt.ItemDataRole.UserRole, (warning.contour_id, warning.point))
            self.warning_list.addItem(item)

    def _refresh_buttons(self) -> None:
        has_model = self.state.model is not None
        self.btn_generate.setEnabled(has_model)
        self.btn_export.setEnabled(has_model)
        self.btn_reset_leads.setEnabled(has_model)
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

    def _lead_override_from_controls(self, side: str) -> Optional[LeadOverride]:
        controls = self._override_controls[side]
        type_data = controls["type"].currentData()
        override = LeadOverride(
            enabled=controls["enabled"].currentData(),
            type=LeadType(type_data) if type_data is not None else None,
        )
        for field in ("length", "radius", "angle", "sweep"):
            if field not in controls:
                continue
            if controls["use_" + field].isChecked():
                setattr(override, field, controls[field].value())
        return None if override.is_empty() else override

    def _on_contour_override_changed(self, *_args) -> None:
        if self._updating or self.state.model is None:
            return
        contour_id = self.state.selected_contour_id
        if contour_id is None:
            return
        override = self.state.current_override(contour_id)
        override.ignored = self.chk_ignore_contour.isChecked()
        override.lead_in = self._lead_override_from_controls("in")
        override.lead_out = self._lead_override_from_controls("out")
        if override.is_empty():
            self.state.reset_contour(contour_id)
        else:
            self.state.update_override(contour_id, override)
        self._refresh_view_and_status()

    def _on_view_selected(self, contour_id: str) -> None:
        self.state.select_contour(contour_id or None)
        self._updating = True
        try:
            self._refresh_selected()
        finally:
            self._updating = False

    def _on_view_toggled(self, contour_id: str) -> None:
        self.state.toggle_contour_selection(contour_id)
        self._refresh_view_and_status()

    def _on_multi_select_toggled(self, checked: bool) -> None:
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
            self._updating = True
            try:
                self._refresh_selected()
            finally:
                self._updating = False
        if point is not None:
            from PySide6.QtCore import QPointF

            self.view.centerOn(QPointF(point[0], -point[1]))

    def _reverse_contour(self) -> None:
        if self.state.selected_contour_id:
            self.state.reverse_contour(self.state.selected_contour_id)
            self._refresh_all(fit=False)

    def _flip_contour(self) -> None:
        if self.state.selected_contour_id:
            self.state.flip_role(self.state.selected_contour_id)
            self._refresh_all(fit=False)

    def _reset_contour(self) -> None:
        if self.state.selected_contour_id:
            self.state.reset_contour(self.state.selected_contour_id)
            self._refresh_all(fit=False)

    def _reset_leads(self) -> None:
        if self.state.model is None:
            return
        self.state.reset_all_leads()
        self._refresh_all(fit=False)

    def _undo(self) -> None:
        if self.state.undo():
            self._refresh_all(fit=False)

    def _redo(self) -> None:
        if self.state.redo():
            self._refresh_all(fit=False)

    def _generate(self) -> None:
        if self.state.model is None:
            return
        process = self._current_process()
        self.state.set_process(process, regenerate=True)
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
