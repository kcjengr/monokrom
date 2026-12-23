"""Exit button wiring.

The button calls ``QApplication.quit()`` (mainwindow.py:378-381). The main
event loop is stubbed in this harness, so the test records the call instead of
letting the session exit. The confirm-exit dialog is not tested: the sim's
custom_config.yml sets ``confirm_exit: false`` and changing it needs a VCP
relaunch.
"""

import pytest
from PySide6.QtWidgets import QApplication

from .helpers import click

pytestmark = pytest.mark.e2e


def test_exit_button_requests_quit(vcp):
    calls = []
    original = QApplication.quit

    def fake_quit(*args, **kwargs):
        calls.append(True)

    QApplication.quit = staticmethod(fake_quit)
    try:
        click(vcp, "exitAppBtn")
    finally:
        QApplication.quit = original

    assert calls == [True]
