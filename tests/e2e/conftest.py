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

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from .helpers import wait_until

REPO_ROOT = Path(__file__).resolve().parents[2]
SIM_SOURCE = REPO_ROOT / "linuxcnc" / "configs" / "sim.monokrom"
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

    from .helpers import process_events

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
    root = tmp_path_factory.mktemp("sim")
    shutil.copytree(SIM_SOURCE, root / "linuxcnc", dirs_exist_ok=True)
    ini = root / "linuxcnc" / "plasmac" / "plasmac_sim.ini"

    text = ini.read_text()
    text = text.replace("DISPLAY = monokrom_plasma", "DISPLAY = dummy")

    # Keep every relative path inside the throwaway copy: the VCP resolves
    # PARAMETER_FILE and PROGRAM_PREFIX against the process CWD.
    nc_files = root / "nc_files"
    nc_files.mkdir(exist_ok=True)
    text = text.replace(
        "PROGRAM_PREFIX = ~/linuxcnc/nc_files",
        "PROGRAM_PREFIX = %s" % nc_files,
    )
    text = text.replace(
        "PARAMETER_FILE = sim.var",
        "PARAMETER_FILE = %s" % (root / "linuxcnc" / "plasmac" / "sim.var"),
    )

    # QtPyVCP's legacy tooltable plugin crashes when DB_PROGRAM is set
    # (STATUS.tool_table is a DataChannel, and the plugin calls .index() on it).
    # Use the file tool table for the sim; the DB path is a qtpyvcp bug.
    text = text.replace(
        "DB_PROGRAM = /usr/bin/env plasma_tooldbpipe", "TOOL_TABLE = tool.tbl"
    )
    ini.write_text(text)
    return root / "linuxcnc"


@pytest.fixture(scope="session")
def nc_files(sim_dir):
    """Temp NC files directory, wired to the sim via PROGRAM_PREFIX."""
    return sim_dir.parent / "nc_files"


@pytest.fixture(scope="session")
def linuxcnc_sim(sim_dir):
    """Run the LinuxCNC plasma sim headless and yield its INI path."""
    ini = sim_dir / "plasmac" / "plasmac_sim.ini"
    log = open(sim_dir / "e2e-linuxcnc.log", "w")
    proc = subprocess.Popen(
        ["linuxcnc", "-r", str(ini)],
        stdin=subprocess.PIPE,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    try:
        wait_until(
            lambda: subprocess.run(
                ["halcmd", "getp", "plasmac.state-out"], capture_output=True
            ).returncode
            == 0,
            timeout=60,
            message="LinuxCNC/HAL did not become ready",
        )
        yield ini
    finally:
        if proc.poll() is None:
            try:
                proc.stdin.write(b"\n")
                proc.stdin.flush()
            except OSError:
                pass
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        log.close()


@pytest.fixture(scope="session")
def vcp(linuxcnc_sim, tmp_path_factory):
    """Launch the MonoKrom VCP in-process against the running sim.

    VCPApplication subclasses QApplication, so this cannot use pytest-qt's
    ``qapp``/``qtbot`` fixtures (a second QApplication would abort). Tests drive
    widgets with ``QTest`` and the helpers instead.
    """
    # Isolate the VCP's persistent state from the developer's real settings.
    state = tmp_path_factory.mktemp("vcp-state")
    os.environ["XDG_CONFIG_HOME"] = str(state / "config")
    os.environ["XDG_DATA_HOME"] = str(state / "data")
    os.environ["INI_FILE_NAME"] = str(linuxcnc_sim)
    os.environ["CONFIG_DIR"] = str(linuxcnc_sim.parent)

    if os.environ.get("DISPLAY"):
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    else:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

    from qtpyvcp.app import launcher

    launch_errors = []
    dialogs = []

    # Never enter the main event loop or block on a modal dialog.
    QApplication.exec = lambda self: 0
    QDialog.exec = lambda self: 0
    launcher.ErrorDialog.exec = lambda self: launch_errors.append(
        "%s: %s" % (self.exc_typ, self.exc_msg)
    )

    def _record(kind):
        def handler(*args, **kwargs):
            dialogs.append((kind, [str(arg) for arg in args]))
            return QMessageBox.StandardButton.Ok

        return staticmethod(handler)

    for kind in ("critical", "warning", "information", "question"):
        setattr(QMessageBox, kind, _record(kind))

    import sys

    sys.argv = ["monokrom_plasma", "--ini", str(linuxcnc_sim)]
    from monokrom.plasma import main

    # The sim's postgui files source each other by relative name, so HAL must
    # run with the config directory as the working directory.
    cwd = os.getcwd()
    os.chdir(linuxcnc_sim.parent)
    try:
        main()
    except SystemExit as exc:
        if exc.code not in (None, 0):
            launch_errors.append(str(exc.code))
    finally:
        os.chdir(cwd)

    import qtpyvcp

    window = qtpyvcp.WINDOWS.get("mainwindow")
    if window is None:
        raise RuntimeError(
            "VCP did not load: launch errors=%r dialogs=%r"
            % (launch_errors, dialogs)
        )
    window.e2e_launch_errors = launch_errors
    window.e2e_dialogs = dialogs
    # Snapshot for the startup test: later tests append to the live lists.
    window.e2e_startup_errors = list(launch_errors)
    window.e2e_startup_dialogs = list(dialogs)

    from .helpers import process_events

    process_events(0.2)
    yield window
    process_events(0.1)
    window.close()
    process_events(0.1)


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

    from .helpers import process_events

    process_events(0.3)
    yield stat
