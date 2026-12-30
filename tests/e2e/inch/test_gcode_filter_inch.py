"""Headless LinuxCNC validation of the filter on an inch-machine sim.

These tests mirror the metric filter checks in ``test_gcode_filter.py`` against
a throwaway copy of the sim configured with ``LINEAR_UNITS = inch``.
"""

import os
import re

import pytest
import linuxcnc
from PySide6.QtWidgets import QPushButton

from ..filter_helpers import (
    editor_text,
    load_and_run,
    reset_wcs,
    wait_loaded_filter_text,
    wait_position,
    write_program,
)
from ..helpers import (
    click,
    hal_get,
    hal_wait,
    mdi_move_to,
    mdi_send,
    process_events,
    wait_ui,
)

pytestmark = pytest.mark.e2e

INCH_G10_EXPR = "[#<_imperial> + #<_metric> * 25.4]"
METRIC_G10_EXPR = "[#<_metric> + #<_imperial> / 25.4]"


def test_inch_machine_units_and_settings(vcp):
    assert vcp._linear_setting == "inch"
    assert abs(vcp.units_per_mm - 1.0 / 25.4) < 1e-4
    assert vcp.filter_machine.currentText() == "HyperTherm 45"
    assert vcp.filter_distance_system.currentText() == "inch"
    assert vcp.filter_pressure_system.currentText() == "psi"

    cuts = vcp.process_filter_service.get_current_cut()
    assert cuts
    assert cuts[0].linearsystem.name == "inch"
    assert abs(vcp.param_kerfwidth.value() - cuts[0].kerf_width) < 1e-3

    expected_settings = {
        "spn_leadin_radius": 3.0 / 25.4,
        "spn_max_hole_size": 50.0 / 25.4,
        "spn_small_hole_threshold": 3.5 / 25.4,
    }
    for widget_name, expected in expected_settings.items():
        widget = getattr(vcp, widget_name)
        assert abs(widget.value() - expected) < 1e-3, widget_name

    expected_pins = {
        "qtpyvcp.plasma-leadin-radius.out": 3.0 / 25.4,
        "qtpyvcp.plasma-max-hole-size.out": 50.0 / 25.4,
        "qtpyvcp.plasma-small-hole-threshold.out": 3.5 / 25.4,
    }
    for pin_name, expected in expected_pins.items():
        value = hal_get(pin_name)
        assert value is not None, pin_name
        assert abs(float(value) - expected) < 1e-3, pin_name


def test_inch_filtered_arcs_and_full_circle_execute(vcp, machine_on, nc_files):
    stat = machine_on
    reset_wcs(vcp)
    path = write_program(
        nc_files / "filter_arcs_inch.ngc",
        ";begin pre-amble\n"
        "G20\nG90\nG40\n"
        ";end pre-amble\n"
        "G0 X0 Y0\n"
        "G1 X0.5 Y0 F60\n"
        "G2 X0.5 Y0.5 I0 J0.25\n"
        "G1 X0 Y0.5\n"
        "G3 X0 Y0 I0 J-0.25\n"
        "G2 X0 Y0 I0.25 J0\n"
        ";end post-amble\n"
        "M30\n",
    )

    load_and_run(vcp, stat, path, "#<blk_scale>")
    wait_position(stat, 0.0, 0.0)

    filtered = editor_text(vcp)
    assert "G20" in filtered
    assert "G21" not in filtered
    assert INCH_G10_EXPR in filtered
    assert METRIC_G10_EXPR not in filtered
    assert "X[0.500*#<blk_scale>*#<shape_mirror>]" in filtered
    assert "o<loop> endwhile" in filtered
    # The preprocessor split the full circle into two half circles.
    assert filtered.count("G2 X[") >= 2
    assert vcp.e2e_dialogs == []


def test_inch_filtered_smart_hole_executes(vcp, machine_on, nc_files):
    stat = machine_on
    reset_wcs(vcp)
    mdi_move_to(vcp, stat, 2.0, 2.0)
    was_checked = vcp.chkb_hole_detect_enable.isChecked()
    vcp.chkb_hole_detect_enable.setChecked(True)
    try:
        hal_wait("qtpyvcp.plasma-hole-detect-enable.checked", "TRUE")

        path = write_program(
            nc_files / "filter_hole_inch.ngc",
            ";begin pre-amble\n"
            "G20\nG90\nG40\n"
            ";end pre-amble\n"
            "(o=0, kw=0.06, ph=0.15, pd=0.5, ch=0.06, fr=100, mt=0.25, "
            "th=0, ca=45, cv=100, pe=0, mc=ms, na=InchHole, jh=0, jd=0)\n"
            "M3 $0 S1\n"
            "G0 X0 Y0.5\n"
            "G1 X0 Y0.5 F100\n"
            "G3 X0 Y0.5 I0 J-0.5\n"
            "M5 $0\n"
            ";end post-amble\n"
            "M30\n",
        )

        load_and_run(vcp, stat, path, "(---- Smart Hole Start ----)")
        assert "(---- Smart Hole End ----)" in editor_text(vcp)
        wait_ui(
            lambda: abs(vcp._material_thickness - 0.25) < 1e-6,
            timeout=5,
            message="inch magic material did not update thickness",
        )
        filtered = editor_text(vcp)
        assert "G20" in filtered
        assert INCH_G10_EXPR in filtered
        assert METRIC_G10_EXPR not in filtered
        # Scaled 0.1181 in lead-in radius takes the curved half-circle path.
        assert "double back arc" in filtered
        # HoleBuilder formats inch coordinates to 6 decimal places.
        assert re.search(r"x-?\d+\.\d{6} y-?\d+\.\d{6}", filtered)
        # The machine started at (2, 2) and must finish on the hole near (0, 0).
        stat.poll()
        assert abs(stat.position[0]) < 0.75
        assert abs(stat.position[1]) < 0.75
        assert vcp.e2e_dialogs == []
    finally:
        vcp.chkb_hole_detect_enable.setChecked(was_checked)
        process_events(0.2)


def test_inch_vcp_generated_quickshape_runs(vcp, machine_on):
    stat = machine_on
    reset_wcs(vcp)
    try:
        # Offset the WCS so the shape around (0, 0) is well inside the travel.
        mdi_send(vcp, "G10 L2 P0 X8 Y8 R0")
        process_events(0.2)

        button = vcp.findChild(QPushButton, "btn_0")
        assert button is not None
        button.click()
        process_events(0.05)
        vcp.id0_dbl_diam.setValue(1.5)
        process_events(0.05)

        before = vcp.latest_real_file
        click(vcp, "btn_qs_refresh")

        def new_file():
            candidate = vcp.latest_real_file
            if candidate and candidate != before and os.path.exists(candidate):
                return candidate
            return None

        path = wait_ui(new_file, timeout=10,
                       message="no new quickshape file was generated")
        assert path
        wait_loaded_filter_text(vcp, "#<blk_scale>")
        wait_loaded_filter_text(vcp, "o<loop> endwhile")
        filtered = editor_text(vcp)
        assert "G20" in filtered
        assert "G21" not in filtered
        assert INCH_G10_EXPR in filtered
        assert METRIC_G10_EXPR not in filtered
        assert "G64 P0.000984 Q0.000984" in filtered
        assert "G64 P0.025" not in filtered
        assert filtered.count("G2 X[") >= 2
        assert vcp.e2e_dialogs == []

        click(vcp, "btnAutoState")
        click(vcp, "btn_cycle_start")

        def running():
            stat.poll()
            return stat.interp_state in (
                linuxcnc.INTERP_READING,
                linuxcnc.INTERP_WAITING,
            )

        wait_ui(running, timeout=10, message="generated shape did not start")

        def done():
            stat.poll()
            return stat.interp_state == linuxcnc.INTERP_IDLE

        wait_ui(done, timeout=25, message="generated shape did not finish")
        assert stat.interpreter_errcode == 0, (
            "interpreter rejected generated shape (errcode=%r):\n%s"
            % (stat.interpreter_errcode, editor_text(vcp))
        )
        stat.poll()
        assert 6.0 <= stat.position[0] <= 10.0
        assert 6.0 <= stat.position[1] <= 10.0
        assert vcp.e2e_dialogs == []
    finally:
        reset_wcs(vcp)
