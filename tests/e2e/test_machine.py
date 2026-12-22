"""Machine power and estop through the real UI."""

import linuxcnc
import pytest

from .helpers import click, wait_ui

pytestmark = pytest.mark.e2e


def _estop(stat):
    stat.poll()
    return bool(stat.estop)


def test_estop_toggles(vcp, machine_on):
    stat = machine_on
    before = _estop(stat)

    click(vcp, "estopbutton")
    wait_ui(
        lambda: _estop(stat) != before,
        timeout=10,
        message="estop did not change state",
    )

    click(vcp, "estopbutton")
    wait_ui(
        lambda: _estop(stat) == before,
        timeout=10,
        message="estop did not return to its original state",
    )


def test_machine_power_toggles(vcp, machine_on):
    stat = machine_on
    stat.poll()
    assert stat.task_state == linuxcnc.STATE_ON

    click(vcp, "btn_machine_power_toggle")
    wait_ui(
        lambda: (stat.poll() is None) and stat.task_state == linuxcnc.STATE_OFF,
        timeout=10,
        message="machine did not turn off",
    )

    click(vcp, "btn_machine_power_toggle")
    wait_ui(
        lambda: (stat.poll() is None) and stat.task_state == linuxcnc.STATE_ON,
        timeout=10,
        message="machine did not turn back on",
    )
