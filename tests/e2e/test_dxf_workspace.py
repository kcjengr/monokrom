"""DXF workspace end-to-end tests through the real VCP."""
import os
import re
from pathlib import Path

import ezdxf
import pytest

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
