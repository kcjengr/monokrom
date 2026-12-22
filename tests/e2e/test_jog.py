"""Jog controls: buttons must move the real machine through HAL."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from .helpers import click, process_events, wait_ui

pytestmark = pytest.mark.e2e


def _press(vcp, widget_name):
    widget = vcp.findChild(QWidget, widget_name)
    assert widget is not None, widget_name
    QTest.mousePress(widget, Qt.LeftButton)
    process_events(0.1)
    return widget


def _release(widget):
    QTest.mouseRelease(widget, Qt.LeftButton)
    process_events(0.1)


def _x(stat):
    stat.poll()
    return stat.position[0]


def test_incremental_jog_moves_one_mm(vcp, machine_on):
    stat = machine_on
    click(vcp, "btn_inc_jog")
    click(vcp, "inc_1")

    before_x = _x(stat)
    before_y = stat.position[1]
    button = _press(vcp, "actionbutton_22")  # X+
    _release(button)

    def moved():
        stat.poll()
        return abs(stat.position[0] - before_x - 1) < 0.01

    wait_ui(moved, timeout=5, message="X did not move by one increment")
    assert abs(stat.position[1] - before_y) < 0.01


def test_continuous_jog_moves_then_stops(vcp, machine_on):
    stat = machine_on
    click(vcp, "btn_cont_jog")

    before_x = _x(stat)
    button = _press(vcp, "actionbutton_22")  # X+
    process_events(0.5)
    _release(button)

    after_x = _x(stat)
    assert after_x - before_x > 0.1

    process_events(0.3)
    settled = _x(stat)
    process_events(0.3)
    assert abs(_x(stat) - settled) < 0.01, "jog did not stop on release"


def test_jog_slider_reset(vcp, machine_on):
    vcp.jog_slider.setValue(30)
    click(vcp, "btn_reset_jog")
    assert vcp.jog_slider.value() == 100
