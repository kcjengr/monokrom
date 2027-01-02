"""DXF workspace end-to-end tests through the real VCP."""
import os
import re
from pathlib import Path

import ezdxf
import pytest

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QGraphicsItem, QWidget

from monokrom.plasma.dxf.geometry import Point, point_tangent_at_fraction
from monokrom.plasma.dxf.model import (
    CutStyle,
    LayerDefaults,
    Placement,
    PlacementMode,
)
from monokrom.plasma.dxf.project import load_sidecar
from .filter_helpers import editor_text, reset_wcs
from .helpers import hal_wait, process_events, wait_ui

pytestmark = pytest.mark.e2e


def _write_dxf(path):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    for a, b in (
        ((0, 0), (100, 0)),
        ((100, 0), (100, 100)),
        ((100, 100), (0, 100)),
        ((0, 100), (0, 0)),
    ):
        msp.add_line(a, b, dxfattribs={"layer": "CUT"})
    msp.add_circle((50, 50), 10, dxfattribs={"layer": "CUT"})
    msp.add_line((0, 0), (20, 20), dxfattribs={"layer": "SLIT"})
    msp.add_text("note", dxfattribs={"layer": "NOTES"})
    doc.saveas(path)
    return path


def _write_nested_dxf(path):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    doc.layers.add("OUTER", color=1)
    doc.layers.add("HOLES", color=3)
    msp = doc.modelspace()
    for a, b in (
        ((0, 0), (100, 0)),
        ((100, 0), (100, 100)),
        ((100, 100), (0, 100)),
        ((0, 100), (0, 0)),
    ):
        msp.add_line(a, b, dxfattribs={"layer": "OUTER"})
    for a, b in (
        ((20, 20), (80, 20)),
        ((80, 20), (80, 80)),
        ((80, 80), (20, 80)),
        ((20, 80), (20, 20)),
    ):
        msp.add_line(a, b, dxfattribs={"layer": "HOLES"})
    doc.saveas(path)
    return path


def _layer_row(workspace, layer_name):
    table = workspace.layer_table
    for row in range(table.rowCount()):
        item = table.item(row, 0)
        if item is not None and item.text() == layer_name:
            return row
    raise AssertionError(f"missing layer row {layer_name}")


def test_dxf_workspace_generates_and_respects_layer_toggle(vcp, machine_on, tmp_path):
    path = _write_dxf(tmp_path / "part.dxf")
    workspace = vcp.dxf_workspace
    workspace._load_dxf(str(path))
    process_events(0.1)

    assert workspace.state.model is not None
    assert workspace.layer_table.rowCount() >= 3
    cuts = workspace.state.toolpath.cuts
    assert len(cuts) == 3  # outer + hole + open slit
    assert workspace.warning_list.count() >= 1  # text/layer warnings

    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)

    before = vcp.latest_real_file
    workspace._generate()

    def generated():
        current = vcp.latest_real_file
        if current and current != before and os.path.exists(current):
            return current
        return None

    raw_path = wait_ui(generated, timeout=10, message="no DXF G-code was loaded")
    raw_text = Path(raw_path).read_text()
    assert "kcomp=1" in raw_text
    assert "G21" in raw_text
    assert raw_text.count("M3 $0 S1") == 3
    assert "G3 I" in raw_text  # full circle hole

    # Toggle the open slit layer to Ignore in the layer table.
    row = _layer_row(workspace, "SLIT")
    combo = workspace.layer_table.cellWidget(row, 2)
    combo.setCurrentIndex(combo.findText("Ignore"))
    process_events(0.1)
    assert workspace.state.layer_ops["SLIT"].value == "ignore"
    assert len(workspace.state.toolpath.cuts) == 2
    sidecar = Path(str(path) + ".mkrom.json")
    assert sidecar.exists()

    before = vcp.latest_real_file
    workspace._generate()
    raw_path2 = wait_ui(generated, timeout=10, message="no second DXF G-code was loaded")
    raw_text2 = Path(raw_path2).read_text()
    assert raw_text2.count("M3 $0 S1") == 2
    assert vcp.e2e_dialogs == []

    # Restore the layer so the sidecar is not left in tmp's read-only state.
    workspace._undo()
    process_events(0.05)
    assert len(workspace.state.toolpath.cuts) == 3


def _click_contour(workspace, contour_id, fraction=0.5):
    cut = next(c for c in workspace.state.toolpath.cuts if c.contour_id == contour_id)
    point, _ = point_tangent_at_fraction(cut.segments, fraction)
    view = workspace.view
    pos = view.mapFromScene(QPointF(point.x, -point.y))
    QTest.mouseClick(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        pos,
    )
    process_events(0.1)


def test_contour_selection_switches_between_nested_contours(
    vcp, machine_on, tmp_path
):
    path = _write_dxf(tmp_path / "select.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)

    cuts = workspace.state.toolpath.cuts
    hole = next(c for c in cuts if c.role.value == "hole")
    outer = next(c for c in cuts if c.role.value == "outer")
    open_contour = next(c for c in cuts if c.role.value == "open")

    # Clicking a nested hole inside the outer profile must select the hole,
    # not the outer contour whose filled path covers the whole part.
    _click_contour(workspace, outer.contour_id)
    assert workspace.state.selected_contour_id == outer.contour_id
    _click_contour(workspace, hole.contour_id)
    assert workspace.state.selected_contour_id == hole.contour_id
    assert hole.contour_id in workspace.selected_label.text()
    _click_contour(workspace, open_contour.contour_id)
    assert workspace.state.selected_contour_id == open_contour.contour_id
    _click_contour(workspace, outer.contour_id)
    assert workspace.state.selected_contour_id == outer.contour_id

    # A warning click still selects and highlights its contour.
    assert workspace.view._selected_id == outer.contour_id

    # Dragging the start marker of the hole still updates its anchor.
    view = workspace.view
    marker = view._start_markers[hole.contour_id]
    start_pos = view.mapFromScene(marker.scenePos())
    target, _ = point_tangent_at_fraction(hole.segments, 0.25)
    target_pos = view.mapFromScene(QPointF(target.x, -target.y))
    QTest.mousePress(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        start_pos,
    )
    QTest.mouseMove(view.viewport(), target_pos)
    QTest.mouseRelease(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        target_pos,
    )
    process_events(0.1)
    assert workspace.state.current_override(hole.contour_id).anchor_fraction == pytest.approx(
        0.25, abs=0.03
    )

    # Clicking blank view space clears the selection and selected panel.
    blank = view.viewport().rect().topLeft() + QPoint(8, 8)
    QTest.mouseClick(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        blank,
    )
    process_events(0.1)
    assert workspace.state.selected_contour_id is None
    assert workspace.state.selected_contour_ids == []
    assert view._selected_ids == set()
    assert not workspace.selected_group.isEnabled()
    assert workspace.selected_label.text() == "Click a contour in the view"


def test_blank_click_clears_multiselect_and_tab_placement_keeps_mode(
    vcp, machine_on, tmp_path
):
    path = _write_dxf(tmp_path / "blankselect.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)
    cuts = workspace.state.toolpath.cuts
    hole = next(c for c in cuts if c.role.value == "hole")
    outer = next(c for c in cuts if c.role.value == "outer")
    view = workspace.view
    blank = view.viewport().rect().topLeft() + QPoint(8, 8)

    workspace.btn_multi_select.setChecked(True)
    process_events(0.05)
    _click_contour(workspace, hole.contour_id)
    _click_contour(workspace, outer.contour_id)
    assert len(workspace.state.selected_contour_ids) == 2
    QTest.mouseClick(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        blank,
    )
    process_events(0.1)
    assert workspace.state.selected_contour_ids == []
    assert workspace.state.selected_contour_id is None
    workspace.btn_multi_select.setChecked(False)
    process_events(0.05)

    _click_contour(workspace, outer.contour_id)
    workspace.btn_place_tabs.setChecked(True)
    process_events(0.05)
    QTest.mouseClick(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        blank,
    )
    process_events(0.1)
    assert workspace.state.selected_contour_ids == []
    assert workspace.btn_place_tabs.isChecked()
    workspace.btn_place_tabs.setChecked(False)


def test_toolpath_view_draws_kerf_band_and_direction_arrows(
    vcp, machine_on, tmp_path
):
    path = _write_dxf(tmp_path / "view.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)

    view = workspace.view
    kerf = workspace.state.process.kerf
    cuts = workspace.state.toolpath.cuts
    assert kerf > 0
    assert view._kerf_width == pytest.approx(kerf)
    assert len(view._kerf_items) == len(cuts)
    for band in view._kerf_items.values():
        pen = band.pen()
        assert not pen.isCosmetic()
        assert pen.widthF() == pytest.approx(kerf)
    for cut in cuts:
        assert view._arrow_items.get(cut.contour_id)

    # The open slit runs diagonally from (0, 0) to (20, 20), so its arrow
    # points north-east; in scene coordinates (Y flipped) that is -45 degrees.
    open_cut = next(c for c in cuts if c.role.value == "open")
    arrows = view._arrow_items[open_cut.contour_id]
    assert arrows[0].rotation() == pytest.approx(-45.0, abs=1.0)


def test_dxf_multiselect_toggle_and_click_selection(vcp, machine_on, tmp_path):
    path = _write_dxf(tmp_path / "selectmulti.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)

    cuts = workspace.state.toolpath.cuts
    hole = next(c for c in cuts if c.role.value == "hole")
    outer = next(c for c in cuts if c.role.value == "outer")

    workspace.btn_multi_select.setChecked(True)
    process_events(0.05)
    _click_contour(workspace, hole.contour_id)
    process_events(0.1)
    _click_contour(workspace, outer.contour_id)
    process_events(0.1)
    assert workspace.state.selected_contour_ids == [
        hole.contour_id,
        outer.contour_id,
    ]
    assert workspace.view._selected_ids == {
        hole.contour_id,
        outer.contour_id,
    }

    _click_contour(workspace, hole.contour_id)
    process_events(0.1)
    assert workspace.state.selected_contour_ids == [outer.contour_id]
    assert workspace.state.selected_contour_id == outer.contour_id

    workspace.btn_multi_select.setChecked(False)
    process_events(0.05)
    _click_contour(workspace, hole.contour_id)
    process_events(0.1)
    assert workspace.state.selected_contour_ids == [hole.contour_id]
    assert workspace.view._selected_ids == {hole.contour_id}


def test_dxf_multiselect_mixed_apply_and_perforate_skip(
    vcp, machine_on, tmp_path
):
    path = _write_dxf(tmp_path / "mixedmulti.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)

    cuts = workspace.state.toolpath.cuts
    hole = next(c for c in cuts if c.role.value == "hole")
    outer = next(c for c in cuts if c.role.value == "outer")
    slit = next(c for c in cuts if c.role.value == "open")

    # Give only the hole a lead-in length override.
    _click_contour(workspace, hole.contour_id)
    process_events(0.1)
    workspace.chk_override_in_use_length.setChecked(True)
    workspace.spin_override_in_length.setValue(5.0)
    process_events(0.1)
    assert workspace.state.current_override(
        hole.contour_id
    ).lead_in.length == pytest.approx(5.0)
    assert workspace.state.current_override(outer.contour_id).lead_in is None

    # Select both: the length fields are mixed.
    workspace.btn_multi_select.setChecked(True)
    process_events(0.05)
    _click_contour(workspace, outer.contour_id)
    process_events(0.1)
    assert "in_use_length" in workspace._mixed_fields
    assert "in_length" in workspace._mixed_fields
    assert workspace.chk_override_in_use_length.checkState() == Qt.CheckState.PartiallyChecked
    assert "(mixed)" in workspace.spin_override_in_length.suffix()
    assert not workspace.btn_apply_selected.isEnabled()

    # Editing a mixed field stages the change until Apply.
    workspace.spin_override_in_length.setValue(6.0)
    process_events(0.05)
    assert workspace.btn_apply_selected.isEnabled()
    assert workspace.state.current_override(
        outer.contour_id
    ).lead_in is None

    # A common-value edit applies immediately without dropping staged fields.
    out_combo = workspace.cmb_override_out_enabled
    out_combo.setCurrentIndex(out_combo.findData(False))
    process_events(0.1)
    assert workspace.state.current_override(
        hole.contour_id
    ).lead_out.enabled is False
    assert workspace.state.current_override(
        outer.contour_id
    ).lead_out.enabled is False
    assert workspace.state.current_override(
        hole.contour_id
    ).lead_in.length == pytest.approx(5.0)
    assert workspace.state.current_override(outer.contour_id).lead_in is None
    assert "in_length" in workspace._staged_fields
    assert workspace.btn_apply_selected.isEnabled()

    workspace.btn_apply_selected.click()
    process_events(0.1)
    assert workspace.state.current_override(
        hole.contour_id
    ).lead_in.length == pytest.approx(6.0)
    assert workspace.state.current_override(
        outer.contour_id
    ).lead_in.length == pytest.approx(6.0)
    assert workspace.state.current_override(
        hole.contour_id
    ).lead_out.enabled is False
    assert not workspace.btn_apply_selected.isEnabled()

    # One undo step reverts the Apply batch edit.
    workspace.btn_undo.click()
    process_events(0.1)
    assert workspace.state.current_override(
        hole.contour_id
    ).lead_in.length == pytest.approx(5.0)
    assert workspace.state.current_override(outer.contour_id).lead_in is None
    assert workspace.state.current_override(
        hole.contour_id
    ).lead_out.enabled is False

    # Mixed open/closed selection with Perforate skips closed contours.
    _click_contour(workspace, hole.contour_id)  # deselect hole
    process_events(0.05)
    _click_contour(workspace, slit.contour_id)  # add open slit
    process_events(0.1)
    assert set(workspace.state.selected_contour_ids) == {
        outer.contour_id,
        slit.contour_id,
    }
    combo = workspace.cmb_cut_style
    combo.setCurrentIndex(combo.findData(CutStyle.PERFORATE.value))
    process_events(0.1)
    assert workspace.state.current_override(
        slit.contour_id
    ).cut_style.style is CutStyle.PERFORATE
    assert workspace.state.current_override(outer.contour_id).cut_style is None
    by_id = {c.contour_id: c for c in workspace.state.toolpath.cuts}
    assert by_id[slit.contour_id].cut_style is CutStyle.PERFORATE
    assert by_id[outer.contour_id].cut_style is CutStyle.NORMAL
    warnings = [
        workspace.warning_list.item(i).text()
        for i in range(workspace.warning_list.count())
    ]
    assert any("Perforation applies only to open contours" in msg for msg in warnings)

    # Clearing a mixed cut-style selection stages "Use default" until Apply.
    combo.setCurrentIndex(combo.findData(None))
    process_events(0.1)
    assert "cut_style" in workspace._staged_fields
    assert workspace.btn_apply_selected.isEnabled()
    assert workspace.state.current_override(
        slit.contour_id
    ).cut_style.style is CutStyle.PERFORATE
    workspace.btn_apply_selected.click()
    process_events(0.1)
    assert workspace.state.current_override(slit.contour_id).cut_style is None
    assert workspace.state.current_override(outer.contour_id).cut_style is None
    by_id = {c.contour_id: c for c in workspace.state.toolpath.cuts}
    assert by_id[slit.contour_id].cut_style is CutStyle.NORMAL
    assert by_id[outer.contour_id].cut_style is CutStyle.NORMAL
    workspace.btn_undo.click()
    process_events(0.1)
    assert workspace.state.current_override(
        slit.contour_id
    ).cut_style.style is CutStyle.PERFORATE
    workspace.btn_redo.click()
    process_events(0.1)
    assert workspace.state.current_override(slit.contour_id).cut_style is None
    workspace.btn_multi_select.setChecked(False)


def test_dxf_selected_contour_cut_style_perforate(vcp, machine_on, tmp_path):
    path = _write_dxf(tmp_path / "cutstyle.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)

    tabs = workspace.selected_contour_tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == [
        "Lead In",
        "Lead Out",
        "Cut Style",
        "Tabs",
    ]
    open_cut = next(
        c for c in workspace.state.toolpath.cuts if c.role.value == "open"
    )
    _click_contour(workspace, open_cut.contour_id)
    process_events(0.1)
    assert workspace.state.selected_contour_id == open_cut.contour_id

    combo = workspace.cmb_cut_style
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "Use layer/global default",
        "Normal Cut",
        "Perforate",
    ]

    combo.setCurrentIndex(combo.findData(CutStyle.PERFORATE.value))
    process_events(0.1)
    override = workspace.state.current_override(open_cut.contour_id)
    assert override.cut_style.style is CutStyle.PERFORATE
    assert workspace.cut_style_stack.currentIndex() == 1
    assert workspace.spin_perforate_cut_size.value() == pytest.approx(20.0)
    assert workspace.spin_perforate_count.value() == 1
    assert workspace.lbl_perforate_gap.text().startswith("4.14")
    assert tabs.isTabEnabled(0)
    assert tabs.isTabEnabled(1)

    workspace.spin_perforate_cut_size.setValue(5.0)
    process_events(0.05)
    workspace.spin_perforate_count.setValue(3)
    process_events(0.1)
    override = workspace.state.current_override(open_cut.contour_id)
    assert override.cut_style.perforate.cut_size == pytest.approx(5.0)
    assert override.cut_style.perforate.cut_count == 3
    assert workspace.lbl_perforate_gap.text().startswith("3.3")
    text = "".join(workspace.state.generate_lines())
    # 2 normal cuts (outer + hole) plus 3 perforation cut sections.
    assert text.count("M3 $0 S1") == 5
    assert len(workspace.view._arrow_items[open_cut.contour_id]) == 3
    assert len(workspace.view._gap_items[open_cut.contour_id]) == 4
    assert open_cut.contour_id in workspace.view._kerf_items

    # Too many cuts clamp and update the field with a warning.
    workspace.spin_perforate_count.setValue(99)
    process_events(0.1)
    assert workspace.spin_perforate_count.value() == 5
    assert workspace.state.current_override(
        open_cut.contour_id
    ).cut_style.perforate.cut_count == 5
    warnings = [
        workspace.warning_list.item(i).text()
        for i in range(workspace.warning_list.count())
    ]
    assert any("Perforation" in message for message in warnings)

    combo.setCurrentIndex(combo.findData(CutStyle.NORMAL.value))
    process_events(0.1)
    assert workspace.cut_style_stack.currentIndex() == 0
    assert tabs.isTabEnabled(0)
    assert tabs.isTabEnabled(1)

    outer = next(
        c for c in workspace.state.toolpath.cuts if c.role.value == "outer"
    )
    _click_contour(workspace, outer.contour_id)
    process_events(0.1)
    perf_index = combo.findData(CutStyle.PERFORATE.value)
    assert not combo.model().item(perf_index).isEnabled()


def test_dxf_layer_defaults_ui_perforate_leads_and_inherit(
    vcp, machine_on, tmp_path
):
    path = _write_dxf(tmp_path / "layerdefaults.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)

    assert not workspace.layer_defaults_group.isEnabled()
    slit_row = _layer_row(workspace, "SLIT")
    workspace.layer_table.selectRow(slit_row)
    process_events(0.1)
    assert workspace.layer_defaults_group.isEnabled()
    assert "SLIT" in workspace.lbl_layer_defaults_target.text()

    # Lead In override fields are stored on the layer default.
    assert not workspace.spin_layer_in_length.isEnabled()
    workspace.chk_layer_in_use_length.setChecked(True)
    process_events(0.05)
    assert workspace.spin_layer_in_length.isEnabled()
    workspace.spin_layer_in_length.setValue(12.0)
    process_events(0.1)
    layer_defaults = workspace.state.layer_defaults["SLIT"]
    assert layer_defaults.lead_in is not None
    assert layer_defaults.lead_in.length == pytest.approx(12.0)
    slit_cut = next(
        c for c in workspace.state.toolpath.cuts if c.role.value == "open"
    )
    lead = slit_cut.lead_in
    assert lead is not None and lead.segments
    seg = lead.segments[0]
    length = ((seg.end.x - seg.start.x) ** 2 + (seg.end.y - seg.start.y) ** 2) ** 0.5
    assert length == pytest.approx(12.0)

    # Undo reverts the layer lead changes one edit at a time.
    workspace.btn_undo.click()
    process_events(0.1)
    assert workspace.state.layer_defaults["SLIT"].lead_in.length == pytest.approx(4.0)
    assert workspace.chk_layer_in_use_length.isChecked()
    assert workspace.spin_layer_in_length.isEnabled()
    workspace.btn_undo.click()
    process_events(0.1)
    assert workspace.state.layer_defaults["SLIT"].lead_in is None
    assert not workspace.chk_layer_in_use_length.isChecked()
    assert not workspace.spin_layer_in_length.isEnabled()

    # Perforate layer default stores cut size + placement and auto-counts.
    combo = workspace.cmb_layer_cut_style
    combo.setCurrentIndex(combo.findData(CutStyle.PERFORATE.value))
    process_events(0.1)
    assert workspace.layer_cut_style_stack.currentIndex() == 1
    workspace.spin_layer_perforate_cut_size.setValue(25.0)
    placement_combo = workspace.cmb_layer_perforate_placement
    placement_combo.setCurrentIndex(
        placement_combo.findData("ends")
    )
    process_events(0.1)
    cut_style = workspace.state.layer_defaults["SLIT"].cut_style
    assert cut_style is not None and cut_style.style is CutStyle.PERFORATE
    assert cut_style.perforate.cut_size == pytest.approx(25.0)
    assert cut_style.perforate.cut_count == 0
    assert cut_style.perforate.placement.value == "ends"
    slit_cut = next(
        c for c in workspace.state.toolpath.cuts if c.role.value == "open"
    )
    assert slit_cut.cut_style is CutStyle.PERFORATE
    assert slit_cut.contour_id in workspace.state.perforation_layouts
    assert workspace.state.perforation_layouts[
        slit_cut.contour_id
    ].count == slit_cut.perforate_count
    assert len(workspace.view._gap_items[slit_cut.contour_id]) >= 2

    # An explicit per-contour Normal overrides the layer Perforate default.
    _click_contour(workspace, slit_cut.contour_id)
    process_events(0.1)
    contour_combo = workspace.cmb_cut_style
    contour_combo.setCurrentIndex(
        contour_combo.findData(CutStyle.NORMAL.value)
    )
    process_events(0.1)
    assert workspace.state.current_override(
        slit_cut.contour_id
    ).cut_style.style is CutStyle.NORMAL
    assert next(
        c for c in workspace.state.toolpath.cuts if c.contour_id == slit_cut.contour_id
    ).cut_style is CutStyle.NORMAL
    assert workspace.state.layer_defaults["SLIT"].cut_style.style is CutStyle.PERFORATE
    workspace.btn_reset_contour.click()
    process_events(0.1)
    assert next(
        c for c in workspace.state.toolpath.cuts if c.contour_id == slit_cut.contour_id
    ).cut_style is CutStyle.PERFORATE

    # "Use global default" resets the layer cut style to inherit.
    workspace.layer_table.selectRow(slit_row)
    process_events(0.05)
    combo.setCurrentIndex(combo.findData(None))
    process_events(0.1)
    assert workspace.state.layer_defaults["SLIT"].cut_style is None
    assert workspace.layer_cut_style_stack.currentIndex() == 0
    assert next(
        c for c in workspace.state.toolpath.cuts if c.contour_id == slit_cut.contour_id
    ).cut_style is CutStyle.NORMAL

    # Perforate on a closed-contour layer warns and keeps normal cuts.
    cut_row = _layer_row(workspace, "CUT")
    workspace.layer_table.selectRow(cut_row)
    process_events(0.05)
    combo.setCurrentIndex(combo.findData(CutStyle.PERFORATE.value))
    process_events(0.1)
    warnings = [
        workspace.warning_list.item(i).text()
        for i in range(workspace.warning_list.count())
    ]
    assert any("Perforation applies only to open contours" in m for m in warnings)
    for cut in workspace.state.toolpath.cuts:
        if cut.role.value in ("outer", "hole"):
            assert cut.cut_style is CutStyle.NORMAL


def test_dxf_selected_contour_clear_overrides_inherit(
    vcp, machine_on, tmp_path
):
    path = _write_dxf(tmp_path / "clearoverrides.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)

    # Give the SLIT layer Perforate and lead-in defaults.
    slit_row = _layer_row(workspace, "SLIT")
    workspace.layer_table.selectRow(slit_row)
    process_events(0.05)
    layer_combo = workspace.cmb_layer_cut_style
    layer_combo.setCurrentIndex(
        layer_combo.findData(CutStyle.PERFORATE.value)
    )
    process_events(0.1)
    workspace.spin_layer_perforate_cut_size.setValue(25.0)
    workspace.chk_layer_in_use_length.setChecked(True)
    process_events(0.05)
    workspace.spin_layer_in_length.setValue(12.0)
    process_events(0.1)

    slit_cut = next(
        c for c in workspace.state.toolpath.cuts if c.role.value == "open"
    )
    _click_contour(workspace, slit_cut.contour_id)
    process_events(0.1)
    combo = workspace.cmb_cut_style
    assert combo.currentData() is None
    assert combo.currentText() == "Use layer/global default"
    assert workspace.cut_style_stack.currentIndex() == 1
    assert "Inheriting layer cut style (Perforate)" in (
        workspace.lbl_cut_style_status.text()
    )
    assert "Inheriting layer lead defaults" in (
        workspace.lbl_lead_in_status.text()
    )

    # Explicit Normal override shows active state, then Use default removes it.
    combo.setCurrentIndex(combo.findData(CutStyle.NORMAL.value))
    process_events(0.1)
    assert workspace.state.current_override(
        slit_cut.contour_id
    ).cut_style.style is CutStyle.NORMAL
    assert "Contour override active (Normal Cut)" in (
        workspace.lbl_cut_style_status.text()
    )
    combo.setCurrentIndex(combo.findData(None))
    process_events(0.1)
    assert workspace.state.current_override(slit_cut.contour_id).cut_style is None
    assert combo.currentData() is None
    assert "Inheriting layer cut style (Perforate)" in (
        workspace.lbl_cut_style_status.text()
    )
    by_id = {c.contour_id: c for c in workspace.state.toolpath.cuts}
    assert by_id[slit_cut.contour_id].cut_style is CutStyle.PERFORATE

    # Switch the layer back to a normal cut so leads are active.
    workspace.layer_table.selectRow(slit_row)
    process_events(0.05)
    layer_combo.setCurrentIndex(layer_combo.findData(None))
    process_events(0.1)
    assert workspace.state.layer_defaults["SLIT"].cut_style is None

    # Per-contour lead override and section reset inherit the layer default.
    workspace.chk_override_in_use_length.setChecked(True)
    process_events(0.05)
    workspace.spin_override_in_length.setValue(7.0)
    process_events(0.1)
    override = workspace.state.current_override(slit_cut.contour_id)
    assert override.lead_in.length == pytest.approx(7.0)
    assert "Contour override active" in (
        workspace.lbl_lead_in_status.text()
    )
    workspace.btn_reset_lead_in.click()
    process_events(0.1)
    assert workspace.state.current_override(slit_cut.contour_id).lead_in is None
    assert "Inheriting layer lead defaults" in (
        workspace.lbl_lead_in_status.text()
    )
    toolpath_cut = next(
        c for c in workspace.state.toolpath.cuts if c.contour_id == slit_cut.contour_id
    )
    seg = toolpath_cut.lead_in.segments[0]
    lead_length = (
        (seg.end.x - seg.start.x) ** 2 + (seg.end.y - seg.start.y) ** 2
    ) ** 0.5
    assert lead_length == pytest.approx(12.0)
    workspace.btn_undo.click()
    process_events(0.1)
    assert workspace.state.current_override(
        slit_cut.contour_id
    ).lead_in.length == pytest.approx(7.0)

    # Section reset buttons clear only their own section.
    combo.setCurrentIndex(combo.findData(CutStyle.NORMAL.value))
    process_events(0.1)
    workspace.btn_reset_cut_style.click()
    process_events(0.1)
    override = workspace.state.current_override(slit_cut.contour_id)
    assert override.cut_style is None
    assert override.lead_in.length == pytest.approx(7.0)
    workspace.btn_reset_lead_in.click()
    process_events(0.1)
    assert not workspace.state.overrides.get(slit_cut.contour_id)
    sidecar, _, error = load_sidecar(str(path))
    assert error is None
    assert slit_cut.contour_id not in sidecar.contours
    workspace.state.set_layer_defaults("SLIT", LayerDefaults())
    workspace._refresh_all(fit=False)


def test_dxf_layer_order_ui_reorder_and_nesting_warning(
    vcp, machine_on, tmp_path
):
    path = _write_nested_dxf(tmp_path / "nestedorder.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)

    # Use the Layers table buttons to move OUTER above HOLES.
    while _layer_row(workspace, "OUTER") > 0:
        workspace.layer_table.selectRow(_layer_row(workspace, "OUTER"))
        process_events(0.05)
        assert workspace.btn_layer_up.isEnabled()
        workspace.btn_layer_up.click()
        process_events(0.05)
    outer_row = _layer_row(workspace, "OUTER")
    holes_row = _layer_row(workspace, "HOLES")
    assert outer_row < holes_row
    assert workspace._selected_layer_name == "OUTER"
    assert not workspace.btn_layer_up.isEnabled()

    # The cross-layer nesting warning is shown prominently and in Warnings.
    process_events(0.05)
    assert not workspace.lbl_cut_order_warning.isHidden()
    banner = workspace.lbl_cut_order_warning.text()
    assert "CUT ORDER CONFLICT WARNING" in banner
    assert "OUTER" in banner and "HOLES" in banner
    warning_items = [
        workspace.warning_list.item(i).text()
        for i in range(workspace.warning_list.count())
    ]
    assert any(
        "[layer_order_containment]" in item and "HOLES" in item
        for item in warning_items
    )
    cuts = workspace.state.toolpath.cuts
    assert [cut.layer for cut in cuts] == ["OUTER", "HOLES"]
    assert "CUT ORDER CONFLICT" in workspace.status_label.text()

    # The real confirmation dialog returns False when no button is clicked.
    from unittest.mock import patch

    with patch(
        "monokrom.plasma.widgets.dxf_workspace.QMessageBox.exec",
        return_value=0,
    ):
        assert workspace._confirm_cut_order_conflicts() is False

    # Generate/Export are blocked when the user cancels the warning dialog.
    original_confirm = workspace._confirm_cut_order_conflicts
    try:
        workspace._confirm_cut_order_conflicts = lambda: False
        before = vcp.latest_real_file
        workspace._generate()
        process_events(0.1)
        assert vcp.latest_real_file == before
        export_path = Path(workspace.state.model.source_path).with_suffix(".ngc")
        if export_path.exists():
            export_path.unlink()
        workspace._export()
        process_events(0.1)
        assert not export_path.exists()
    finally:
        workspace._confirm_cut_order_conflicts = original_confirm

    # Moving HOLES above OUTER clears the warning and changes cut order.
    while _layer_row(workspace, "HOLES") > _layer_row(workspace, "OUTER"):
        workspace.layer_table.selectRow(_layer_row(workspace, "HOLES"))
        process_events(0.05)
        workspace.btn_layer_up.click()
        process_events(0.05)
    assert workspace._selected_layer_name == "HOLES"
    assert not workspace.btn_layer_up.isEnabled()
    assert workspace.btn_layer_down.isEnabled()
    process_events(0.1)
    assert workspace.lbl_cut_order_warning.isHidden()
    warning_items = [
        workspace.warning_list.item(i).text()
        for i in range(workspace.warning_list.count())
    ]
    assert not any("[layer_order_containment]" in item for item in warning_items)
    cuts = workspace.state.toolpath.cuts
    assert cuts[0].layer == "HOLES"
    assert cuts[-1].layer == "OUTER"
    sidecar, _, error = load_sidecar(str(path))
    assert error is None
    assert sidecar.layer_order.index("HOLES") < sidecar.layer_order.index("OUTER")


def test_dxf_tab_placement_drag_leads_and_clear(vcp, machine_on, tmp_path):
    path = _write_dxf(tmp_path / "tabsui.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)
    cuts = workspace.state.toolpath.cuts
    outer = next(c for c in cuts if c.role.value == "outer")
    slit = next(c for c in cuts if c.role.value == "open")

    # Enter Place Tabs mode and click three arbitrary positions on the outer cut.
    workspace.btn_place_tabs.click()
    process_events(0.05)
    assert workspace.btn_place_tabs.isChecked()
    assert workspace.view._place_tabs is True
    for fraction in (0.10, 0.40, 0.75):
        _click_contour(workspace, outer.contour_id, fraction)
    override = workspace.state.current_override(outer.contour_id)
    assert override.tabs == pytest.approx([0.10, 0.40, 0.75], abs=0.01)
    cut = next(
        c for c in workspace.state.toolpath.cuts
        if c.contour_id == outer.contour_id
    )
    assert cut.cut_style is CutStyle.TABS
    assert len(cut.cut_runs) == 3
    assert len(workspace.view._tab_bars) == 3
    assert workspace.lbl_tabs_count.text() == "3 tabs"
    assert workspace.state.selected_contour_id == outer.contour_id

    # Clicking an existing tab glyph in placement mode removes it.
    first_fraction = override.tabs[1]
    _click_contour(workspace, outer.contour_id, first_fraction)
    assert len(workspace.state.current_override(outer.contour_id).tabs) == 2
    assert len(workspace.view._tab_bars) == 2
    assert workspace.lbl_tabs_count.text() == "2 tabs"

    # Open contours reject tab placement with a warning.
    _click_contour(workspace, slit.contour_id)
    assert workspace.state.current_override(slit.contour_id).tabs == []
    warning_texts = [
        workspace.warning_list.item(i).text()
        for i in range(workspace.warning_list.count())
    ]
    assert any("[tabs_open_contour]" in text for text in warning_texts)

    # Re-add a third tab, then exit placement mode and select the outer contour.
    _click_contour(workspace, outer.contour_id, 0.55)
    workspace.btn_place_tabs.click()
    process_events(0.05)
    assert not workspace.btn_place_tabs.isChecked()
    _click_contour(workspace, outer.contour_id, 0.5)
    assert workspace.state.selected_contour_id == outer.contour_id
    assert workspace.lbl_tabs_count.text() == "3 tabs"
    assert workspace.chk_tabs_leads.isEnabled()
    assert not workspace.chk_tabs_leads.isChecked()

    # Enable leads at tab breaks and confirm per-run leads appear.
    workspace.chk_tabs_leads.setChecked(True)
    process_events(0.1)
    override = workspace.state.current_override(outer.contour_id)
    assert override.tab_leads is True
    cut = next(
        c for c in workspace.state.toolpath.cuts
        if c.contour_id == outer.contour_id
    )
    assert cut.run_leads is not None and len(cut.run_leads) == 3
    assert all(
        lead_in is not None and lead_in.segments
        for lead_in, _ in cut.run_leads
    )

    # New glyph visuals: hollow offset handles, bracket tab, cased leads,
    # fixed screen markers, and selected-contour emphasis.
    view = workspace.view
    marker = view._start_markers[outer.contour_id]
    assert marker.brush().style() == Qt.BrushStyle.NoBrush
    assert (
        marker.flags()
        & QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations
    )
    key = (outer.contour_id, 0)
    assert view._tab_handles[key].brush().style() == Qt.BrushStyle.NoBrush
    center, handle_point = view._tab_grab_points[key]
    assert center != handle_point
    assert view._tab_casings[key].pen().widthF() > view._tab_bars[key].pen().widthF()
    assert view._tab_bars[key].opacity() == pytest.approx(1.0)
    assert len(view._tab_caps[key]) == 2
    selected_cores = [
        item
        for contour_id, kind, item in view._glyph_meta
        if contour_id == outer.contour_id and kind == "lead_core"
    ]
    unselected_cores = [
        item
        for contour_id, kind, item in view._glyph_meta
        if contour_id != outer.contour_id and kind == "lead_core"
    ]
    assert selected_cores and unselected_cores
    assert selected_cores[0].pen().widthF() == pytest.approx(4.0)
    assert selected_cores[0].opacity() == pytest.approx(1.0)
    assert unselected_cores[0].pen().widthF() == pytest.approx(2.5)
    assert 0.0 < unselected_cores[0].opacity() < 1.0
    assert any(kind == "lead_arrow" for _, kind, _ in view._glyph_meta)
    assert any(kind == "pierce" for _, kind, _ in view._glyph_meta)

    # Changing global tab width rebuilds the tabs and updates the label.
    workspace.spin_tab_width.setValue(8.0)
    process_events(0.1)
    assert workspace.state.settings.tab_width == pytest.approx(8.0)
    out = next(
        c for c in workspace.state.toolpath.cuts
        if c.contour_id == outer.contour_id
    )
    assert out.tab_width == pytest.approx(8.0)
    assert "8" in workspace.lbl_tab_width_info.text()
    sidecar, _, error = load_sidecar(str(path))
    assert error is None
    assert sidecar.tab_width == pytest.approx(8.0)
    assert sidecar.contours[outer.contour_id].tabs
    text = "".join(workspace.state.generate_lines())
    # 3 tab runs on outer + 1 hole cut + 1 open slit cut.
    assert text.count("M3 $0 S1") == 5
    assert text.count("M5 $0") == 5

    # Drag a tab glyph along the contour in normal mode.
    view = workspace.view
    cut = next(
        c for c in workspace.state.toolpath.cuts
        if c.contour_id == outer.contour_id
    )
    old_fraction = workspace.state.current_override(outer.contour_id).tabs[-1]
    new_fraction = 0.90
    old_point, _ = point_tangent_at_fraction(cut.segments, old_fraction)
    new_point, _ = point_tangent_at_fraction(cut.segments, new_fraction)
    old_pos = view.mapFromScene(QPointF(old_point.x, -old_point.y))
    new_pos = view.mapFromScene(QPointF(new_point.x, -new_point.y))
    QTest.mousePress(
        view.viewport(), Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier, old_pos,
    )
    process_events(0.05)
    QTest.mouseMove(view.viewport(), new_pos)
    process_events(0.05)
    QTest.mouseRelease(
        view.viewport(), Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier, new_pos,
    )
    process_events(0.1)
    tabs_after = workspace.state.current_override(outer.contour_id).tabs
    assert len(tabs_after) == 3
    assert tabs_after[-1] == pytest.approx(new_fraction, abs=0.03)

    # Remove-last and clear buttons update the contour.
    workspace.btn_remove_last_tab.click()
    process_events(0.1)
    assert len(workspace.state.current_override(outer.contour_id).tabs) == 2
    workspace.btn_clear_tabs.click()
    process_events(0.1)
    assert workspace.state.current_override(outer.contour_id).tabs == []
    assert workspace.state.current_override(outer.contour_id).tab_leads is False
    cut = next(
        c for c in workspace.state.toolpath.cuts
        if c.contour_id == outer.contour_id
    )
    assert cut.cut_style is CutStyle.NORMAL
    workspace.state.set_tab_width(5.0)
    workspace._refresh_all(fit=False)


def test_dxf_layer_no_kerf_checkbox(vcp, machine_on, tmp_path):
    path = _write_dxf(tmp_path / "nokerf.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)

    row = _layer_row(workspace, "CUT")
    checkbox = workspace.layer_table.cellWidget(row, 3)
    assert checkbox is not None
    assert not checkbox.isChecked()
    checkbox.setChecked(True)
    process_events(0.1)

    assert workspace.state.layer_no_kerf["CUT"] is True
    assert all(
        not cut.kerf_compensated
        for cut in workspace.state.toolpath.cuts
        if cut.layer == "CUT"
    )
    text = "".join(workspace.state.generate_lines())
    assert re.search(r"G3 I[-0-9.]+ J[-0-9.]+\n", text) is None
    data, warnings, error = load_sidecar(str(path))
    assert error is None
    assert data.layer_no_kerf.get("CUT") is True

    checkbox.setChecked(False)
    process_events(0.1)
    assert workspace.state.layer_no_kerf["CUT"] is False
    assert all(
        cut.kerf_compensated
        for cut in workspace.state.toolpath.cuts
        if cut.layer == "CUT"
    )


def test_dxf_origin_placement_controls_marker_and_sidecar(
    vcp, machine_on, tmp_path
):
    path = _write_dxf(tmp_path / "place.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)

    assert workspace.tabwidget.indexOf(workspace.tab_placement) >= 0
    assert workspace.btn_origin_dxf.isChecked()
    assert workspace.btn_origin_dxf.isCheckable()
    assert workspace.state.placement.mode is PlacementMode.DXF_ORIGIN
    assert workspace.view._origin_marker == Point(0.0, 0.0)
    assert workspace.view._origin_marker_items
    assert not workspace.placement_custom_group.isEnabled()

    baseline = "".join(workspace.state.generate_lines())

    workspace.btn_origin_bottom_right.setChecked(True)
    process_events(0.1)
    assert workspace.state.placement.mode is PlacementMode.BOTTOM_RIGHT
    assert workspace.state.placement_offset == pytest.approx((-100.0, 0.0))
    marker = workspace.view._origin_marker
    assert marker.x == pytest.approx(100.0)
    assert marker.y == pytest.approx(0.0)
    shifted_text = "".join(workspace.state.generate_lines())
    before = re.search(r"G0 X([-0-9.]+) Y([-0-9.]+)", baseline)
    after = re.search(r"G0 X([-0-9.]+) Y([-0-9.]+)", shifted_text)
    assert before and after
    assert float(after.group(1)) == pytest.approx(float(before.group(1)) - 100.0, abs=1e-4)
    assert float(after.group(2)) == pytest.approx(float(before.group(2)), abs=1e-4)

    workspace.btn_origin_custom.setChecked(True)
    process_events(0.05)
    assert workspace.placement_custom_group.isEnabled()
    workspace.spin_origin_offset_x.setValue(10.0)
    workspace.spin_origin_offset_y.setValue(20.0)
    process_events(0.1)
    assert workspace.state.placement.mode is PlacementMode.CUSTOM_OFFSET
    assert workspace.state.placement_offset == pytest.approx((10.0, 20.0))
    marker = workspace.view._origin_marker
    assert marker.x == pytest.approx(-10.0)
    assert marker.y == pytest.approx(-20.0)
    data, warnings, error = load_sidecar(str(path))
    assert error is None and warnings == []
    assert data.placement.mode is PlacementMode.CUSTOM_OFFSET
    assert data.placement.offset_x == pytest.approx(10.0)
    assert data.placement.offset_y == pytest.approx(20.0)

    workspace.btn_origin_reset.click()
    process_events(0.1)
    assert workspace.state.placement == Placement()
    assert workspace.btn_origin_dxf.isChecked()
    assert workspace.view._origin_marker == Point(0.0, 0.0)


def test_dxf_export_writes_sibling_ngc(vcp, machine_on, tmp_path):
    path = _write_dxf(tmp_path / "exported.dxf")
    expected = tmp_path / "exported.ngc"
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace._load_dxf(str(path))
    process_events(0.1)
    before_dialogs = len(vcp.e2e_dialogs)
    workspace.btn_export.click()
    process_events(0.1)
    assert expected.exists()
    assert "kcomp=1" in expected.read_text()
    assert len(vcp.e2e_dialogs) == before_dialogs
    assert workspace.status_label.text() == "Exported exported.ngc"


def test_dxf_open_uses_common_overlay_dialog(vcp, machine_on, tmp_path):
    path = _write_dxf(tmp_path / "overlay.dxf")
    workspace = vcp.dxf_workspace
    vcp.mainTabWidget.setCurrentWidget(vcp.tab_dxf)
    process_events(0.05)
    workspace.btn_open.click()
    process_events(0.1)

    dialog = workspace._dxf_open_dialog
    assert dialog is not None
    assert dialog.isVisible()
    view = dialog.findChild(QWidget, "dxf_filelistview")
    assert view is not None
    assert "*.dxf" in view.model.nameFilters()

    view.setCurrentDirectory(str(tmp_path))
    process_events(0.1)
    index = view.model.index(str(path))
    assert index.isValid()
    view.openSelectedItem(index)
    process_events(0.2)

    assert workspace.state.model is not None
    assert workspace.state.model.source_path == str(path)
    assert not dialog.isVisible()
    assert vcp.e2e_dialogs == []


def test_dxf_smart_hole_keeps_compensated_size(vcp, machine_on, tmp_path):
    """A compensated DXF hole must pass through smart holes at the right size."""
    path = _write_dxf(tmp_path / "hole.dxf")
    workspace = vcp.dxf_workspace
    reset_wcs(vcp)
    was_checked = vcp.chkb_hole_detect_enable.isChecked()
    vcp.chkb_hole_detect_enable.setChecked(True)
    try:
        hal_wait("qtpyvcp.plasma-hole-detect-enable.checked", "TRUE")
        kerf = workspace._current_process().kerf
        workspace._load_dxf(str(path))
        process_events(0.1)
        before = vcp.latest_real_file
        workspace._generate()

        def filtered():
            if vcp.latest_real_file == before:
                return None
            text = editor_text(vcp)
            if "(---- Smart Hole Start ----)" in text:
                return text
            return None

        text = wait_ui(filtered, timeout=10, message="DXF smart hole was not generated")
        match = re.search(r"\(Hole Center x=50\.0 y=50\.0 r=([0-9.]+)", text)
        assert match, text[:2000]
        # Nominal hole radius is 10 mm; the smart-hole toolpath must be
        # 10 - kerf/2, not 10 - kerf (which would be double compensation).
        assert float(match.group(1)) == pytest.approx(10.0 - kerf / 2.0, abs=1e-3)
        assert vcp.e2e_dialogs == []
    finally:
        vcp.chkb_hole_detect_enable.setChecked(was_checked)
        process_events(0.2)
