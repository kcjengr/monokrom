"""Startup and navigation smoke tests for the full VCP."""

import pytest
from PySide6.QtWidgets import QTabWidget, QWidget

from .helpers import process_events

pytestmark = pytest.mark.e2e

# Tab widgets in mainwindow.ui and the pages they contain.
TAB_WIDGETS = {
    "mainTabWidget": [
        "tab_main",
        "tab_parameters",
        "tab_conversational",
        "tab_settings",
        "tab_diagnostics",
        "tab_dxf",
    ],
    "tabWidget_leftcolumn": ["tab_4", "tab_3"],
    "tabwidget_midcolumn": ["tab_run_monitor", "tab_jog"],
    "tabs_ctl_run_right": ["tab_7", "tab_5", "tab_13"],
    "tabWidget": ["tab_8", "tab_10", "tab_12"],
    "tab_holes_and_slots": ["tab_holes", "tab_slots", "tab_hole_insructions"],
    "tabwidget_3": ["tab_settings_thcarc", "tab_settings_machine"],
}


def test_vcp_starts_clean(vcp):
    assert vcp.e2e_startup_errors == []
    assert vcp.e2e_startup_dialogs == []
    assert vcp.isVisible()


@pytest.mark.parametrize("tab_widget,pages", list(TAB_WIDGETS.items()))
def test_tabs_are_selectable(vcp, tab_widget, pages):
    tabs = vcp.findChild(QTabWidget, tab_widget)
    assert tabs is not None, "missing tab widget %s" % tab_widget

    for page_name in pages:
        page = vcp.findChild(QWidget, page_name)
        assert page is not None, "missing page %s" % page_name
        tabs.setCurrentWidget(page)
        process_events(0.05)
        assert tabs.currentWidget() is page


def test_mdi_panel_visibility(vcp, machine_on):
    mdi = vcp.findChild(QWidget, "mdiFrame")
    btn_mdi = vcp.findChild(QWidget, "btnMdiState")
    btn_manual = vcp.findChild(QWidget, "btnManualState")
    assert None not in (mdi, btn_mdi, btn_manual)
    assert btn_mdi.isEnabled()

    # Earlier tests may have left the MDI panel open; reset to MANUAL.
    btn_manual.click()
    process_events(0.05)
    assert mdi.isHidden()

    btn_mdi.click()
    process_events(0.05)
    assert not mdi.isHidden()
    btn_manual.click()
    process_events(0.05)
    assert mdi.isHidden()
