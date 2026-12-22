"""End-to-end sheet alignment: the real UI against the real LinuxCNC sim."""

import math

import pytest

from .helpers import click, mdi_move_to, process_events, wait_ui

pytestmark = pytest.mark.e2e


def test_two_point_alignment_sets_rotation(vcp, machine_on):
    stat = machine_on
    dialog_count = len(vcp.e2e_dialogs)

    # Point 1 and point 2 on a vertical line: the sheet is rotated 90 degrees.
    mdi_move_to(vcp, stat, 100, 20)
    click(vcp, "btn_laser")

    pt1 = click(vcp, "btn_sheet_align_pt1")
    assert pt1.isChecked()

    mdi_move_to(vcp, stat, 100, 120)
    pt2 = click(vcp, "btn_sheet_align_pt2")
    assert pt2.isChecked()

    click(vcp, "btn_sheet_doalign")

    expected = math.degrees(math.atan2(120 - 20, 100 - 100))  # 90

    def rotated():
        stat.poll()
        return abs(stat.rotation_xy - expected) < 0.01

    wait_ui(rotated, timeout=15, message="rotation was not applied: %r" % stat.rotation_xy)

    assert len(vcp.e2e_dialogs) == dialog_count, vcp.e2e_dialogs[dialog_count:]


def test_alignment_without_points_warns(vcp, machine_on):
    dialog_count = len(vcp.e2e_dialogs)

    button = vcp.btn_sheet_doalign
    button.setEnabled(True)
    button.click()
    process_events(0.1)

    new = vcp.e2e_dialogs[dialog_count:]
    assert any(kind == "warning" for kind, _ in new), new
