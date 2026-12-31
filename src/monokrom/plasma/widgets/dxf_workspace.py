"""DXF workspace tab widget: layer mapping, defaults, warnings, and editor."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..dxf.model import (
    ContourOverride,
    LeadOverride,
    LeadSettings,
    LeadType,
    Operation,
    Role,
)
from ..dxf.presets import Presets
from ..dxf.workspace import DxfWorkspaceState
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


def _make_spin(parent, maximum=10000.0, decimals=3) -> QDoubleSpinBox:
    spin = QDoubleSpinBox(parent)
    spin.setDecimals(decimals)
    spin.setRange(0.0, maximum)
    spin.setSingleStep(0.5)
    return spin


class DxfWorkspace(QWidget):
    """Integrated DXF tab at the same level as the QuickShape workspace."""

    def __init__(self, parent=None, state: Optional[DxfWorkspaceState] = None) -> None:
        super().__init__(parent)
        self.state = state if state is not None else DxfWorkspaceState()
        self.service = None
        self._updating = False
        self._build_ui()
        self._refresh_all(fit=False)

    # -- Setup ----------------------------------------------------------------

    def bind_service(self, service) -> None:
        self.service = service

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        top = QHBoxLayout()
        self.btn_open = QPushButton("Open DXF")
        self.btn_generate = QPushButton("Generate G-code")
        self.btn_export = QPushButton("Export G-code...")
        self.btn_reset_leads = QPushButton("Reset leads")
        self.btn_undo = QPushButton("Undo")
        self.btn_redo = QPushButton("Redo")
        for button in (
            self.btn_open,
            self.btn_generate,
            self.btn_export,
            self.btn_reset_leads,
            self.btn_undo,
            self.btn_redo,
        ):
            top.addWidget(button)
        self.status_label = QLabel("No DXF loaded")
        top.addWidget(self.status_label, 1)
        root.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter, 1)

        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setMinimumWidth(330)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(4, 4, 4, 4)
        left_layout.setSpacing(6)
        left_scroll.setWidget(left)

        # Layers
        layers_group = QGroupBox("Layers")
        layers_layout = QVBoxLayout(layers_group)
        self.layer_table = QTableWidget(0, 3, self)
        self.layer_table.setHorizontalHeaderLabels(["Layer", "Entities", "Operation"])
        self.layer_table.horizontalHeader().setStretchLastSection(True)
        self.layer_table.verticalHeader().setVisible(False)
        self.layer_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.layer_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.layer_table.setMinimumHeight(120)
        layers_layout.addWidget(self.layer_table)
        left_layout.addWidget(layers_group)

        # Lead defaults
        defaults_group = QGroupBox("Lead defaults")
        defaults_form = QFormLayout(defaults_group)
        self.chk_lead_in = QCheckBox("Lead-in enabled")
        self.cmb_lead_in_type = QComboBox()
        for label, value in LEAD_IN_TYPES:
            self.cmb_lead_in_type.addItem(label, value.value)
        self.spin_lead_in_length = _make_spin(self)
        self.spin_lead_in_radius = _make_spin(self)
        self.spin_lead_in_angle = _make_spin(self, maximum=180.0)
        self.spin_lead_in_sweep = _make_spin(self, maximum=360.0)
        self.chk_lead_out = QCheckBox("Lead-out enabled")
        self.cmb_lead_out_type = QComboBox()
        for label, value in LEAD_OUT_TYPES:
            self.cmb_lead_out_type.addItem(label, value.value)
        self.spin_lead_out_length = _make_spin(self)
        self.spin_lead_out_radius = _make_spin(self)
        self.spin_lead_out_sweep = _make_spin(self, maximum=360.0)
        self.spin_overburn_length = _make_spin(self)
        defaults_form.addRow(self.chk_lead_in)
        defaults_form.addRow("Lead-in type", self.cmb_lead_in_type)
        defaults_form.addRow("Lead-in length", self.spin_lead_in_length)
        defaults_form.addRow("Lead-in radius", self.spin_lead_in_radius)
        defaults_form.addRow("Lead-in angle", self.spin_lead_in_angle)
        defaults_form.addRow("Lead-in sweep", self.spin_lead_in_sweep)
        defaults_form.addRow(self.chk_lead_out)
        defaults_form.addRow("Lead-out type", self.cmb_lead_out_type)
        defaults_form.addRow("Lead-out length", self.spin_lead_out_length)
        defaults_form.addRow("Lead-out radius", self.spin_lead_out_radius)
        defaults_form.addRow("Lead-out sweep", self.spin_lead_out_sweep)
        defaults_form.addRow("Overburn length", self.spin_overburn_length)
        left_layout.addWidget(defaults_group)

        # Selected contour
        self.selected_group = QGroupBox("Selected contour")
        selected_layout = QVBoxLayout(self.selected_group)
        self.selected_label = QLabel("Click a contour in the view")
        selected_layout.addWidget(self.selected_label)
        selected_buttons = QHBoxLayout()
        self.chk_ignore_contour = QCheckBox("Ignore")
        self.btn_reverse = QPushButton("Reverse")
        self.btn_flip = QPushButton("Flip inside/outside")
        self.btn_reset_contour = QPushButton("Reset contour")
        selected_buttons.addWidget(self.chk_ignore_contour)
        selected_buttons.addWidget(self.btn_reverse)
        selected_buttons.addWidget(self.btn_flip)
        selected_layout.addLayout(selected_buttons)
        selected_buttons2 = QHBoxLayout()
        selected_buttons2.addWidget(self.btn_reset_contour)
        selected_layout.addLayout(selected_buttons2)

        self._override_controls = {}
        for side, title in (("in", "Lead-in override"), ("out", "Lead-out override")):
            controls = {}
            form = QFormLayout()
            form.addRow(QLabel(title))
            enabled_combo = QComboBox()
            enabled_combo.addItem("Use default", None)
            enabled_combo.addItem("Enabled", True)
            enabled_combo.addItem("Disabled", False)
            controls["enabled"] = enabled_combo
            form.addRow("Enabled", enabled_combo)
            type_combo = QComboBox()
            type_combo.addItem("Use default", None)
            for label, value in (
                LEAD_IN_TYPES if side == "in" else LEAD_OUT_TYPES
            ):
                type_combo.addItem(label, value.value)
            controls["type"] = type_combo
            form.addRow("Type", type_combo)
            for field, maximum in (
                ("length", 10000.0),
                ("radius", 10000.0),
                ("angle", 180.0),
                ("sweep", 360.0),
            ):
                if side == "out" and field == "angle":
                    continue
                check = QCheckBox("Override " + field)
                spin = _make_spin(self, maximum=maximum)
                controls["use_" + field] = check
                controls[field] = spin
                form.addRow(check, spin)
            self._override_controls[side] = controls
            selected_layout.addLayout(form)
        left_layout.addWidget(self.selected_group)
        left_layout.addStretch(1)

        # Warnings
        warnings_group = QGroupBox("Warnings")
        warnings_layout = QVBoxLayout(warnings_group)
        self.warning_list = QListWidget()
        self.warning_list.setMinimumHeight(100)
        warnings_layout.addWidget(self.warning_list)
        left_layout.addWidget(warnings_group)

        self.view = ToolpathView()
        self.view.setMinimumSize(420, 360)
        splitter.addWidget(left_scroll)
        splitter.addWidget(self.view)
        splitter.setStretchFactor(1, 1)

        # Connections
        self.btn_open.clicked.connect(self._open_dxf)
        self.btn_generate.clicked.connect(self._generate)
        self.btn_export.clicked.connect(self._export)
        self.btn_reset_leads.clicked.connect(self._reset_leads)
        self.btn_undo.clicked.connect(self._undo)
        self.btn_redo.clicked.connect(self._redo)
        self.view.contourSelected.connect(self._on_view_selected)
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
            for key, widget in controls.items():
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
            self._refresh_warnings()
            self._refresh_buttons()
            self.view.set_data(
                self.state.model,
                self.state.toolpath,
                self.state.selected_contour_id,
                fit=fit,
            )
        finally:
            self._updating = False

    def _refresh_view_and_status(self) -> None:
        self._updating = True
        try:
            self._refresh_warnings()
            self._refresh_buttons()
            self.view.set_data(
                self.state.model,
                self.state.toolpath,
                self.state.selected_contour_id,
                fit=False,
            )
        finally:
            self._updating = False

    def _refresh_layers(self) -> None:
        model = self.state.model
        self.layer_table.setRowCount(0)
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

    def _open_dxf(self) -> None:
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
        source = Path(self.state.model.source_path)
        default_path = str(source.with_suffix(".ngc"))
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export G-code",
            default_path,
            "G-code (*.ngc);;All files (*)",
        )
        if not path:
            return
        try:
            if self.service is not None:
                self.service.export_gcode(lines, path)
            else:
                Path(path).write_text("".join(lines), encoding="utf-8")
        except Exception as exc:
            QMessageBox.warning(self, "Could not save G-code", str(exc))
            return
        self.status_label.setText(f"Exported {Path(path).name}")
        self._refresh_view_and_status()
