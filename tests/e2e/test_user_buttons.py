"""User buttons call their configured subroutines."""

import pytest

from .helpers import click, mdi_send, process_events, wait_ui

pytestmark = pytest.mark.e2e


def _reset_wcs(vcp):
    mdi_send(vcp, "G10 L2 P0 X0 Y0 R0")
    process_events(0.2)


def _wait_position(stat, x, y, timeout=10):
    def arrived():
        stat.poll()
        return abs(stat.position[0] - x) < 0.01 and abs(stat.position[1] - y) < 0.01

    wait_ui(arrived, timeout=timeout, message="did not reach (%s, %s)" % (x, y))


def _click_ready(vcp, name):
    button = getattr(vcp, name)
    wait_ui(button.isEnabled, timeout=5, message="%s stayed disabled" % name)
    click(vcp, name)


def test_user_buttons_run_their_programs(vcp, machine_on):
    stat = machine_on
    _reset_wcs(vcp)

    _click_ready(vcp, "user1")
    _wait_position(stat, 100, 50)

    _click_ready(vcp, "user2")
    _wait_position(stat, 50, 100)


def test_unassigned_user_buttons_do_not_crash(vcp, machine_on):
    dialog_count = len(vcp.e2e_dialogs)
    for index in range(4, 11):
        click(vcp, "user%d" % index)
    process_events(0.2)
    assert len(vcp.e2e_dialogs) == dialog_count
