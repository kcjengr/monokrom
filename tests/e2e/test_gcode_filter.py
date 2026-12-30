"""Headless LinuxCNC validation of plasma_gcode_preprocessor output.

These tests load representative programs through the real LinuxCNC sim, so the
configured ``[FILTER] plasma_gcode_preprocessor`` rewrites them before the
interpreter sees them. They then run the filtered programs and assert that
LinuxCNC accepted and executed the rewritten G-code (arcs, full-circle split,
named-variable transforms, smart-hole replacement and VCP-generated quickshapes).
"""

import os

import pytest
import linuxcnc
from PySide6.QtWidgets import QPushButton

from .filter_helpers import (
    editor_text,
    load_and_run,
    reset_wcs,
    wait_hal_number,
    wait_loaded_filter_text,
    wait_position,
    write_program,
)
from .helpers import (
    click,
    hal_wait,
    mdi_move_to,
    mdi_send,
    process_events,
    wait_ui,
)

pytestmark = pytest.mark.e2e


def test_filtered_arcs_and_full_circle_execute(vcp, machine_on, nc_files):
    stat = machine_on
    reset_wcs(vcp)
    path = write_program(
        nc_files / "filter_arcs.ngc",
        ";begin pre-amble\n"
        "G21\nG90\nG40\n"
        ";end pre-amble\n"
        "G0 X0 Y0\n"
        "G1 X10 Y0 F600\n"
        "G2 X10 Y10 I0 J5\n"
        "G1 X0 Y10\n"
        "G3 X0 Y0 I0 J-5\n"
        "G2 X0 Y0 I5 J0\n"
        ";end post-amble\n"
        "M30\n",
    )

    load_and_run(vcp, stat, path, "#<blk_scale>")
    wait_position(stat, 0.0, 0.0)

    filtered = editor_text(vcp)
    # The preprocessor wrapped the program and split the full circle in two.
    assert "#<array_columns>" in filtered
    assert "G21" in filtered
    assert "G20" not in filtered
    assert "[#<_metric> + #<_imperial> / 25.4]" in filtered
    assert "[#<_imperial> + #<_metric> * 25.4]" not in filtered
    assert "o<loop> endwhile" in filtered
    assert filtered.count("G2 X[") >= 2
    assert vcp.e2e_dialogs == []


def test_filtered_transform_executes_at_transformed_position(vcp, machine_on, nc_files):
    stat = machine_on
    reset_wcs(vcp)

    vcp.gcode_mirror.setChecked(True)
    vcp.gcode_flip.setChecked(True)
    vcp.gcode_scale.setValue(2.0)
    try:
        hal_wait("qtpyvcp.gcode-mirror.checked", "TRUE")
        hal_wait("qtpyvcp.gcode-flip.checked", "TRUE")
        wait_hal_number("qtpyvcp.gcode-scale.out", 2.0)

        # With scale 2 and mirror + flip, (-10, -6) becomes (20, 12).
        path = write_program(
            nc_files / "filter_transform.ngc",
            ";begin pre-amble\n"
            "G21\nG90\nG40\n"
            ";end pre-amble\n"
            "G0 X-5 Y-4\n"
            "G1 X-10 Y-6 F600\n"
            ";end post-amble\n"
            "M30\n",
        )

        load_and_run(vcp, stat, path, "#<shape_mirror> = -1")
        filtered = editor_text(vcp)
        assert "#<shape_flip> = -1" in filtered
        assert "#<blk_scale> = 2" in filtered
        wait_position(stat, 20.0, 12.0)
        assert vcp.e2e_dialogs == []
    finally:
        vcp.gcode_mirror.setChecked(False)
        vcp.gcode_flip.setChecked(False)
        vcp.gcode_scale.setValue(1.0)
        process_events(0.2)


def test_filtered_smart_hole_executes(vcp, machine_on, nc_files):
    stat = machine_on
    reset_wcs(vcp)
    mdi_move_to(vcp, stat, 50, 50)
    was_checked = vcp.chkb_hole_detect_enable.isChecked()
    vcp.chkb_hole_detect_enable.setChecked(True)
    try:
        hal_wait("qtpyvcp.plasma-hole-detect-enable.checked", "TRUE")

        path = write_program(
            nc_files / "filter_hole.ngc",
            ";begin pre-amble\n"
            "G21\nG90\nG40\n"
            ";end pre-amble\n"
            "(o=0, kw=2, ph=5, pd=0.1, ch=1.5, fr=600, mt=3, th=0, "
            "ca=80, cv=40, pe=0, mc=ms, na=FilterHole, jh=0, jd=0)\n"
            "M3 $0 S1\n"
            "G0 X0 Y10\n"
            "G1 X0 Y10 F600\n"
            "G3 X0 Y10 I0 J-10\n"
            "M5 $0\n"
            ";end post-amble\n"
            "M30\n",
        )

        load_and_run(vcp, stat, path, "(---- Smart Hole Start ----)")
        assert "(---- Smart Hole End ----)" in editor_text(vcp)
        # The machine started out at (50, 50); completing the generated hole
        # code must leave it on the hole around (0, 0).
        stat.poll()
        assert abs(stat.position[0]) < 15.0
        assert abs(stat.position[1]) < 15.0
        assert vcp.e2e_dialogs == []
    finally:
        vcp.chkb_hole_detect_enable.setChecked(was_checked)
        process_events(0.2)


def test_vcp_generated_quickshape_runs(vcp, machine_on):
    stat = machine_on
    reset_wcs(vcp)
    try:
        # Offset the WCS so the shape around (0, 0) stays well inside the
        # machine travel limits (X/Y min is -2.001).
        mdi_send(vcp, "G10 L2 P0 X200 Y200 R0")
        process_events(0.2)

        button = vcp.findChild(QPushButton, "btn_0")
        assert button is not None
        button.click()
        process_events(0.05)
        vcp.id0_dbl_diam.setValue(40)
        process_events(0.05)

        before = vcp.latest_real_file
        click(vcp, "btn_qs_refresh")

        def new_file():
            path = vcp.latest_real_file
            if path and path != before and os.path.exists(path):
                return path
            return None

        path = wait_ui(new_file, timeout=10,
                       message="no new quickshape file was generated")
        assert path
        wait_loaded_filter_text(vcp, "#<blk_scale>")
        wait_loaded_filter_text(vcp, "o<loop> endwhile")
        filtered = editor_text(vcp)
        assert "G21" in filtered
        assert "G20" not in filtered
        assert "G64 P0.025 Q0.025" in filtered
        assert "G64 P0.000984" not in filtered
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
        assert 100.0 <= stat.position[0] <= 300.0
        assert 100.0 <= stat.position[1] <= 300.0
        assert vcp.e2e_dialogs == []
    finally:
        reset_wcs(vcp)
