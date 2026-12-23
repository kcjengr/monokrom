"""Machine power and estop through the real UI."""

import linuxcnc
import pytest
from PySide6.QtWidgets import QWidget

from .helpers import click, mdi_move_to, process_events, wait_ui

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
    import linuxcnc

    stat = machine_on
    stat.poll()
    assert not all(stat.homed[:3])

    # The sim's home switches sit at X=1 and Y=0.5 and are shared, so LinuxCNC
    # refuses to home while they are already closed. Park below both first.
    mdi_move_to(vcp, stat, -1, -1)
    process_events(0.2)

    # Jogging switches motion to teleop mode, which blocks homing.
    cmd = linuxcnc.command()
    cmd.mode(linuxcnc.MODE_MANUAL)
    cmd.teleop_enable(0)
    cmd.wait_complete()
    process_events(0.2)

    button = vcp.findChild(QWidget, "actionbutton_15")
    click(vcp, "actionbutton_15")
    wait_ui(
        lambda: (stat.poll() is None) and all(stat.homed[:3]),
        timeout=30,
        message=(
            "joints did not home: enabled=%r homed=%r motion_mode=%r "
            "task_mode=%r task_state=%r interp=%r exec=%r"
            % (
                button.isEnabled(),
                stat.homed[:3],
                stat.motion_mode,
                stat.task_mode,
                stat.task_state,
                stat.interp_state,
                stat.exec_state,
            )
        ),
    )
    assert all(abs(value) < 0.01 for value in stat.position[:3])
