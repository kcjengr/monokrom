"""HAL wiring contract: every pin the postgui chain touches must exist.

The pin list is derived from the HAL files that the sim actually loads, so it
cannot drift from the configuration the way a hand-maintained list would.
"""

import re

import pytest

from .helpers import hal_get

pytestmark = pytest.mark.e2e

NET_LINE = re.compile(r"^net\s+\S+\s+(.*)$")
SOURCE_LINE = re.compile(r"^source\s+(\S+)")
QTPYVCP_PIN = re.compile(r"qtpyvcp\.[A-Za-z0-9_.-]+")

# External-trigger pins created by MainWindow._create_hal_pins (mainwindow.py).
EXTERNAL_TRIGGERS = [
    "qtpyvcp.btn-feed-hold.external-trigger",
    "qtpyvcp.btn-stop-abort.external-trigger",
    "qtpyvcp.btn-laser.external-trigger",
    "qtpyvcp.btn-sheet-align-pt1.external-trigger",
    "qtpyvcp.btn-sheet-align-pt2.external-trigger",
    "qtpyvcp.btn-sheet-doalign.external-trigger",
]


def _hal_files(path, seen=None):
    """Follow ``source`` includes and return every HAL file reachable."""
    seen = seen if seen is not None else []
    path = path.resolve()
    if path in seen or not path.exists():
        return seen
    seen.append(path)
    for line in path.read_text().splitlines():
        match = SOURCE_LINE.match(line.strip())
        if match:
            _hal_files(path.parent / match.group(1), seen)
    return seen


def _referenced_qtpyvcp_pins(files):
    pins = set()
    for path in files:
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            match = NET_LINE.match(line)
            if not match:
                continue
            rest = match.group(1).replace("=>", " ").replace("<=", " ")
            pins.update(QTPYVCP_PIN.findall(rest))
    return pins


def test_postgui_pins_exist(vcp, sim_dir):
    files = _hal_files(sim_dir / "plasmac" / "postgui_call_list_plasmac_sim.hal")
    assert len(files) > 1, "postgui includes were not followed: %r" % files

    pins = _referenced_qtpyvcp_pins(files)
    assert len(pins) > 20, "suspiciously few pins parsed: %r" % sorted(pins)

    missing = sorted(pin for pin in pins if hal_get(pin) is None)
    assert missing == [], "postgui references missing VCP pins: %r" % missing


@pytest.mark.parametrize("pin", EXTERNAL_TRIGGERS)
def test_external_trigger_pins_exist(vcp, pin):
    assert hal_get(pin) is not None
