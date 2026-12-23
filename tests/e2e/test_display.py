"""Display state: the DRO and homed indicators follow LinuxCNC."""

import pytest

from .helpers import home_all, mdi_move_to, mdi_send, wait_ui

pytestmark = pytest.mark.e2e


def _dros(vcp, axis):
    # Imported lazily: mk_dro pulls in qtpyvcp.actions, which needs a running VCP.
    from monokrom.common.widgets.mk_dro.mk_dro import MonokromDroWidget

    return [w for w in vcp.findChildren(MonokromDroWidget) if w.axisNumber == axis]


def _dro_value(widget):
    try:
        return float(widget.ui.dro_entry.text())
    except ValueError:
        return None


def test_dro_follows_machine_position(vcp, machine_on):
    stat = machine_on
    mdi_send(vcp, "G10 L2 P0 X0 Y0 R0")
    mdi_move_to(vcp, stat, 10, 10)

    for axis, expected in ((0, 10.0), (1, 10.0)):
        dros = _dros(vcp, axis)
        assert dros, "no DRO widget for axis %d" % axis
        wait_ui(
            lambda: all(
                value is not None and abs(value - expected) < 0.01
                for value in (_dro_value(w) for w in dros)
            ),
            timeout=5,
            message="axis %d DRO does not show %s: %r"
            % (axis, expected, [_dro_value(w) for w in dros]),
        )


def test_homed_indicator_follows_homing(vcp, machine_on):
    stat = machine_on
    stat.poll()

    if not all(stat.homed[:3]):
        for axis in range(3):
            dros = _dros(vcp, axis)
            assert dros
            assert not any(w.axisHomed for w in dros), "axis %d starts homed" % axis

    home_all(vcp, stat)

    wait_ui(
        lambda: all(w.axisHomed for axis in range(3) for w in _dros(vcp, axis)),
        timeout=10,
        message="homed indicators did not follow the homed state",
    )
