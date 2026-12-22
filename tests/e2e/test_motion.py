"""Motion tests driven through the VCP's MDI panel."""

import pytest
from PySide6.QtWidgets import QWidget

from .helpers import process_events, wait_ui

pytestmark = pytest.mark.e2e


def _open_mdi(vcp):
    button = vcp.findChild(QWidget, "btnMdiState")
    assert button is not None and button.isEnabled()
    button.click()
    process_events(0.2)


def test_mdi_moves_axes(vcp, machine_on):
    stat = machine_on
    _open_mdi(vcp)

    entry = vcp.findChild(QWidget, "mdiEntry")
    send = vcp.findChild(QWidget, "btnMdiSend")
    assert entry is not None and send is not None

    before = tuple(stat.position[:2])
    entry.setText("G0 X10 Y10")
    send.click()

    def moved():
        stat.poll()
        return (
            abs(stat.position[0] - before[0] - 10) < 0.01
            and abs(stat.position[1] - before[1] - 10) < 0.01
        )

    def state():
        stat.poll()
        return (
            "position=%r task_mode=%r interp=%r exec=%r dialogs=%r"
            % (
                stat.position[:3],
                stat.task_mode,
                stat.interp_state,
                stat.exec_state,
                vcp.e2e_dialogs,
            )
        )

    try:
        wait_ui(moved, timeout=10)
    except TimeoutError as exc:
        raise AssertionError("MDI move failed: %s" % state()) from exc
    assert vcp.e2e_dialogs == []
