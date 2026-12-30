"""Fixtures for end-to-end tests.

These tests launch the real LinuxCNC plasma sim and the MonoKrom VCP, so they
are opt-in (``--run-e2e``) and need a LinuxCNC install.

Flow:
  1. ``sim_dir``     - a throwaway copy of the shipped sim config, with the GUI
                       decoupled (``DISPLAY = dummy``) so LinuxCNC core can run
                       headless.
  2. ``linuxcnc_sim`` - the LinuxCNC process and HAL/NML session.
  3. ``vcp``          - the MonoKrom VCP running in this process, using the
                       same INI and HAL session.
"""

import re
import shutil
from pathlib import Path

import pytest

from .helpers import process_events, wait_until
from .sim_harness import (
    REPO_ROOT,
    prepare_sim_dir,
    start_linuxcnc,
    start_vcp,
)

ARTIFACTS_DIR = Path(__file__).parent / "artifacts"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Record each phase report on the item so fixtures can inspect failures."""
    outcome = yield
    report = outcome.get_result()
    setattr(item, "rep_" + report.when, report)


@pytest.fixture(autouse=True)
def capture_artifacts(request, vcp):
    """On failure, save a screenshot, the dialogs and the LinuxCNC log."""
    yield

    reports = [
        getattr(request.node, "rep_" + phase, None)
        for phase in ("setup", "call")
    ]
    if not any(report is not None and report.failed for report in reports):
        return

    name = re.sub(r"[^A-Za-z0-9_.-]", "_", request.node.name)
    out = ARTIFACTS_DIR / name
    out.mkdir(parents=True, exist_ok=True)
    vcp.grab().save(str(out / "window.png"))
    (out / "dialogs.txt").write_text(repr(vcp.e2e_dialogs))
    log = request.getfixturevalue("sim_dir") / "e2e-linuxcnc.log"
    if log.exists():
        shutil.copy(log, out / "linuxcnc.log")


@pytest.fixture(autouse=True)
def reset_ui(vcp):
    """Return the panel to MANUAL with the alignment chain cleared."""
    from PySide6.QtWidgets import QWidget

    manual = vcp.findChild(QWidget, "btnManualState")
    if manual is not None and manual.isEnabled():
        manual.click()
        process_events(0.05)

    if vcp.btn_laser.isChecked():
        vcp.btn_laser.click()
    else:
        # Re-apply the reset state without toggling the laser on.
        vcp.on_sheet_align_laser(False)
    process_events(0.05)

    pause = vcp.findChild(QWidget, "btnMdiPauseQ")
    if pause is not None and pause.isChecked():
        pause.click()
        process_events(0.05)

    yield


@pytest.fixture(scope="session")
def repo_root():
    return REPO_ROOT


@pytest.fixture(scope="session")
def sim_dir(tmp_path_factory):
    """Throwaway copy of the sim config, decoupled from the GUI."""
    return prepare_sim_dir(tmp_path_factory.mktemp("sim"), units="mm")


@pytest.fixture(scope="session")
def nc_files(sim_dir):
    """Temp NC files directory, wired to the sim via PROGRAM_PREFIX."""
    return sim_dir.parent / "nc_files"


@pytest.fixture(scope="session")
def linuxcnc_sim(sim_dir):
    """Run the LinuxCNC plasma sim headless and yield its INI path."""
    ini = sim_dir / "plasmac" / "plasmac_sim.ini"
    with start_linuxcnc(ini) as running_ini:
        yield running_ini


@pytest.fixture(scope="session")
def vcp(linuxcnc_sim, tmp_path_factory):
    """Launch the MonoKrom VCP in-process against the running sim.

    VCPApplication subclasses QApplication, so this cannot use pytest-qt's
    ``qapp``/``qtbot`` fixtures (a second QApplication would abort). Tests drive
    widgets with ``QTest`` and the helpers instead.
    """
    state = tmp_path_factory.mktemp("vcp-state")
    with start_vcp(linuxcnc_sim, state) as window:
        yield window


@pytest.fixture
def machine_on(linuxcnc_sim, vcp):
    """Bring the sim to a powered state and let the VCP catch up."""
    import linuxcnc

    cmd = linuxcnc.command()
    stat = linuxcnc.stat()

    def refresh():
        stat.poll()
        return stat

    if refresh().estop:
        cmd.state(linuxcnc.STATE_ESTOP_RESET)
        cmd.wait_complete()
    if refresh().task_state != linuxcnc.STATE_ON:
        cmd.state(linuxcnc.STATE_ON)
        cmd.wait_complete()
    wait_until(
        lambda: refresh().task_state == linuxcnc.STATE_ON and not stat.estop,
        timeout=10,
        message="machine did not turn on",
    )

    process_events(0.3)
    yield stat
