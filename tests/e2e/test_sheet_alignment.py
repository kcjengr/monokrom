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


def _set_both_points(vcp, stat):
    mdi_move_to(vcp, stat, 100, 20)
    click(vcp, "btn_laser")
    click(vcp, "btn_sheet_align_pt1")
    mdi_move_to(vcp, stat, 100, 120)
    click(vcp, "btn_sheet_align_pt2")


def test_alignment_chain_enables_in_order(vcp, machine_on):
    click(vcp, "btn_laser")
    assert vcp.btn_sheet_align_pt1.isEnabled()
    assert not vcp.btn_sheet_align_pt2.isEnabled()
    assert not vcp.btn_sheet_doalign.isEnabled()

    mdi_move_to(vcp, machine_on, 50, 10)
    click(vcp, "btn_sheet_align_pt1")
    assert vcp.btn_sheet_align_pt2.isEnabled()
    assert not vcp.btn_sheet_doalign.isEnabled()

    mdi_move_to(vcp, machine_on, 50, 60)
    click(vcp, "btn_sheet_align_pt2")
    assert vcp.btn_sheet_doalign.isEnabled()


def test_laser_off_resets_chain(vcp, machine_on):
    _set_both_points(vcp, machine_on)
    click(vcp, "btn_laser")

    assert not vcp.btn_sheet_align_pt1.isEnabled()
    assert not vcp.btn_sheet_align_pt1.isChecked()
    assert not vcp.btn_sheet_align_pt2.isEnabled()
    assert not vcp.btn_sheet_align_pt2.isChecked()
    assert not vcp.btn_sheet_doalign.isEnabled()


def test_alignment_aborts_when_a_command_is_not_queued(vcp, machine_on, monkeypatch):
    stat = machine_on
    _set_both_points(vcp, stat)
    dialog_count = len(vcp.e2e_dialogs)
    rotation_before = stat.rotation_xy

    real = vcp.hal.send_mdi
    calls = []

    def flaky(cmd):
        calls.append(cmd)
        if len(calls) == 3:
            return False
        return real(cmd)

    monkeypatch.setattr(vcp.hal, "send_mdi", flaky)
    click(vcp, "btn_sheet_doalign")

    assert len(calls) == 3, calls
    assert calls[-1].startswith("G10 L20"), calls
    new = vcp.e2e_dialogs[dialog_count:]
    assert any(kind == "critical" for kind, _ in new), new
    assert vcp.sheet_align_service.get_current_points() == (None, None)
    stat.poll()
    assert stat.rotation_xy == rotation_before


def test_alignment_aborts_on_motion_error(vcp, machine_on, monkeypatch):
    stat = machine_on
    _set_both_points(vcp, stat)
    dialog_count = len(vcp.e2e_dialogs)

    calls = []
    real = vcp.hal.send_mdi
    monkeypatch.setattr(vcp.hal, "send_mdi", lambda cmd: calls.append(cmd) or real(cmd))
    monkeypatch.setattr(vcp.hal, "check_error", lambda: 1)
    click(vcp, "btn_sheet_doalign")

    new = vcp.e2e_dialogs[dialog_count:]
    assert any(kind == "critical" for kind, _ in new), new
    assert vcp.sheet_align_service.get_current_points() == (None, None)
    assert len(calls) == 1, calls
