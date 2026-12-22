"""MDI panel helpers and queue behaviour."""

import pytest
from PySide6.QtWidgets import QWidget

from monokrom.plasma import mdi_text

from .helpers import click, process_events, wait_ui

pytestmark = pytest.mark.e2e


def _entry(vcp):
    return vcp.findChild(QWidget, "mdiEntry")


def _open_mdi(vcp):
    button = vcp.findChild(QWidget, "btnMdiState")
    assert button is not None and button.isEnabled()
    button.click()
    process_events(0.1)


def _history_row(history, text):
    for index in range(history.count()):
        item = history.item(index)
        if item is not None and item.text() == text:
            return item
    return None


def test_params_button_populates_parameter_buttons(vcp, machine_on):
    _open_mdi(vcp)
    entry = _entry(vcp)

    entry.setText("G1")
    click(vcp, "btnMdiParams")
    expected = mdi_text.gcode_words()["G1"]
    for index, word in enumerate(expected, start=1):
        assert getattr(vcp, "btnGcodeP%d" % index).text() == word

    entry.setText("Q99")
    click(vcp, "btnMdiParams")
    for index in range(1, 11):
        assert getattr(vcp, "btnGcodeP%d" % index).text() == ""


def test_backspace_and_space_edit_entry(vcp, machine_on):
    _open_mdi(vcp)
    entry = _entry(vcp)

    entry.setText("G0X1")
    click(vcp, "btnMdiBksp")
    assert entry.text() == "G0X"

    click(vcp, "btnMdiSpace")
    assert entry.text() == "G0X "


def test_mdi_queue_executes_and_marks_done(vcp, machine_on):
    from qtpyvcp.widgets.input_widgets.mdihistory_widget import MDIHistory

    stat = machine_on
    _open_mdi(vcp)
    command = "G53 G0 X1.234 Y2.345"
    _entry(vcp).setText(command)
    click(vcp, "btnMdiSend")

    history = vcp.mdihistory
    item = wait_ui(
        lambda: _history_row(history, command),
        timeout=5,
        message="command never appeared in the MDI queue",
    )
    wait_ui(
        lambda: item.data(MDIHistory.MDQQ_ROLE) == MDIHistory.MDIQ_DONE,
        timeout=10,
        message="queued command never finished",
    )

    def arrived():
        stat.poll()
        return abs(stat.position[0] - 1.234) < 0.01 and abs(stat.position[1] - 2.345) < 0.01

    wait_ui(arrived, timeout=10, message="MDI command did not move the machine")


def test_row_up_down_reorders_queue(vcp, machine_on):
    from qtpyvcp.widgets.input_widgets.mdihistory_widget import MDIHistory

    _open_mdi(vcp)
    history = vcp.mdihistory

    pause = vcp.findChild(QWidget, "btnMdiPauseQ")
    pause.click()
    process_events(0.1)

    first = "G53 G0 X3.111 Y3.111"
    second = "G53 G0 X4.222 Y4.222"
    for command in (first, second):
        _entry(vcp).setText(command)
        click(vcp, "btnMdiSend")

    row_first = history.row(_history_row(history, first))
    row_second = history.row(_history_row(history, second))
    assert row_first >= 0 and row_second >= 0
    assert row_second == row_first + 1

    history.setCurrentRow(row_second)
    click(vcp, "btnMdiRowUp")
    assert history.item(row_first).text() == second
    assert history.item(row_second).text() == first

    # Resume and drain the queue before the next test.
    pause.click()
    wait_ui(
        lambda: _history_row(history, first).data(MDIHistory.MDQQ_ROLE)
        == MDIHistory.MDIQ_DONE,
        timeout=15,
        message="queue did not drain",
    )
    process_events(0.2)
