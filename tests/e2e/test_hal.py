"""HAL round-trip tests: UI controls must reach the real LinuxCNC pins."""

import pytest

from .helpers import hal_get, hal_get_signal, hal_wait, process_events

pytestmark = pytest.mark.e2e


def test_laser_toggle_reaches_plasmac(vcp, machine_on):
    button = vcp.findChild(type(vcp.btn_laser), "btn_laser")
    assert button is not None
    process_events(0.1)

    # The sim nets the button to the plasmac:laser-on signal, but attaches no
    # plasmac.laser-on pin to it, so check the pin and the signal.
    assert hal_get("qtpyvcp.laser.checked") == "FALSE"
    button.click()
    process_events(0.2)
    hal_wait("qtpyvcp.laser.checked", "TRUE")
    assert hal_get_signal("plasmac:laser-on") == "TRUE"

    button.click()
    process_events(0.2)
    hal_wait("qtpyvcp.laser.checked", "FALSE")


def test_thc_enable_checkbox_reaches_plasmac(vcp, machine_on):
    checkbox = vcp.thc_enabled
    process_events(0.1)

    checkbox.setChecked(not checkbox.isChecked())
    process_events(0.2)
    hal_wait("plasmac.thc-enable", "TRUE" if checkbox.isChecked() else "FALSE")


def test_probe_speed_spinbox_reaches_plasmac(vcp, machine_on):
    spinbox = vcp.probe_speed
    spinbox.setValue(321)
    process_events(0.2)
    hal_wait("plasmac.probe-feed-rate", "321")
