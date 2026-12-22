"""QuickShape generation through the real UI."""

import os
from pathlib import Path

import pytest
from PySide6.QtWidgets import QPushButton

from .helpers import click, process_events, wait_ui

pytestmark = pytest.mark.e2e

SHAPE_COUNT = 14


def _generate(vcp):
    """Click REFRESH and return the generated G-code text."""
    before = vcp.latest_real_file
    click(vcp, "btn_qs_refresh")

    def new_file():
        path = vcp.latest_real_file
        if path and path != before and os.path.exists(path):
            return path
        return None

    path = wait_ui(new_file, timeout=10, message="no new G-code file was generated")
    return Path(path).read_text()


@pytest.mark.parametrize("index", range(SHAPE_COUNT))
def test_each_shape_generates_gcode(vcp, machine_on, index):
    button = vcp.findChild(QPushButton, "btn_%d" % index)
    assert button is not None, "missing shape button %d" % index
    button.click()
    process_events(0.05)
    assert vcp.details_pages.currentIndex() == index

    dialog_count = len(vcp.e2e_dialogs)
    content = _generate(vcp)

    assert content.strip()
    assert ";begin post-amble" in content
    assert content.strip().splitlines()[-1].strip().startswith("M30")
    assert len(vcp.e2e_dialogs) == dialog_count, vcp.e2e_dialogs[dialog_count:]


def test_n_square_parameter_changes_output(vcp, machine_on):
    vcp.findChild(QPushButton, "btn_9").click()
    process_events(0.05)
    first = _generate(vcp)

    vcp.id9_dbl_w.setValue(vcp.id9_dbl_w.value() + 10)
    second = _generate(vcp)

    assert first != second
