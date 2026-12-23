"""Load, run, pause and abort a program."""

import linuxcnc
import pytest

from .helpers import click, wait_ui

pytestmark = pytest.mark.e2e


def _write(path, text):
    path.write_text(text)
    return path


def _load_and_start(vcp, stat, path):
    click(vcp, "btn_load_newest")
    wait_ui(
        lambda: vcp.latest_real_file == str(path),
        timeout=10,
        message="newest file was not loaded",
    )
    click(vcp, "btnAutoState")
    click(vcp, "btn_cycle_start")


def test_load_newest_and_run(vcp, machine_on, nc_files):
    stat = machine_on
    path = _write(nc_files / "smoke.ngc", "G21 G90\nG0 X5 Y5\nM2\n")

    _load_and_start(vcp, stat, path)

    def done():
        stat.poll()
        return (
            stat.interp_state == linuxcnc.INTERP_IDLE
            and abs(stat.position[0] - 5) < 0.01
            and abs(stat.position[1] - 5) < 0.01
        )

    wait_ui(done, timeout=15, message="program did not finish at the expected position")
    assert vcp.e2e_dialogs == []


def test_pause_and_abort(vcp, machine_on, nc_files):
    stat = machine_on
    path = _write(nc_files / "long.ngc", "G21 G90\nG4 P30\nM2\n")
    _load_and_start(vcp, stat, path)

    # Wait until the program is actually executing.
    wait_ui(
        lambda: (stat.poll() is None)
        and stat.interp_state in (linuxcnc.INTERP_READING, linuxcnc.INTERP_WAITING),
        timeout=10,
        message="program never started",
    )

    click(vcp, "btn_feed_hold")
    wait_ui(
        lambda: (stat.poll() is None) and stat.paused,
        timeout=10,
        message="program was not paused",
    )

    click(vcp, "btn_stop_abort")
    wait_ui(
        lambda: (stat.poll() is None) and stat.interp_state == linuxcnc.INTERP_IDLE,
        timeout=10,
        message="program was not aborted",
    )
