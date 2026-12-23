"""Machine power and estop through the real UI."""

import linuxcnc
import pytest

from .helpers import click, home_all, wait_ui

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
    cmd = linuxcnc.command()

    # Drop power through LinuxCNC (the UI button is only enabled in
    # ESTOP_RESET state), then bring it back through the button.
    cmd.state(linuxcnc.STATE_ESTOP)
    cmd.wait_complete()
    wait_ui(
        lambda: (stat.poll() is None) and bool(stat.estop),
        timeout=10,
        message="estop did not engage: state=%r estop=%r mode=%r"
        % (stat.task_state, stat.estop, stat.task_mode),
    )

    cmd.state(linuxcnc.STATE_ESTOP_RESET)
    cmd.wait_complete()
    wait_ui(
        lambda: (stat.poll() is None)
        and stat.task_state == linuxcnc.STATE_ESTOP_RESET,
        timeout=10,
        message="machine did not reach ESTOP_RESET",
    )
    wait_ui(
        lambda: vcp.btn_machine_power_toggle.isEnabled(),
        timeout=5,
        message="power button stayed disabled in ESTOP_RESET",
    )

    click(vcp, "btn_machine_power_toggle")
    wait_ui(
        lambda: (stat.poll() is None) and stat.task_state == linuxcnc.STATE_ON,
        timeout=10,
        message="machine did not turn back on",
    )


def test_home_all(vcp, machine_on):
    stat = machine_on

    home_all(vcp, stat)

    assert all(abs(value) < 0.01 for value in stat.position[:3])
