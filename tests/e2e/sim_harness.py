"""Reusable LinuxCNC sim and MonoKrom VCP harness for end-to-end tests."""

import os
import re
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path

import yaml

from .helpers import process_events, wait_until

REPO_ROOT = Path(__file__).resolve().parents[2]
SIM_SOURCE = REPO_ROOT / "linuxcnc" / "configs" / "sim.monokrom"

_INCH_FACTOR = 1.0 / 25.4
# Metric-authored VCP settings with linear machine-unit values.
_INCH_VCP_LINEAR_SETTINGS = {
    "plasma_max_hole_size": 50.0,
    "plasma_leadin_radius": 3.0,
    "plasma_small_hole_threshold": 3.5,
    "plasma_arc1_distance": 80.0,
    "plasma_arc2_distance": 20.0,
    "plasma_arc3_distance": 20.0,
    "thc_safe_height": 25.0,
    "probe_float_travel": 3.2,
    "probe_height": 15.0,
    "probe_skip_ihs": 0.0,
    "probe_speed": 200.0,
    "probe_setup_speed": 3000.0,
    "arc_height_per_volt": 0.1,
}
_LINEAR_SECTION_KEYS = {
    "DISPLAY": {
        "DEFAULT_LINEAR_VELOCITY",
        "MAX_LINEAR_VELOCITY",
        "MIN_LINEAR_VELOCITY",
    },
    "PLASMAC": {"SLAT_TOP"},
    "TRAJ": {
        "DEFAULT_LINEAR_VELOCITY",
        "MAX_LINEAR_VELOCITY",
        "DEFAULT_LINEAR_ACCELERATION",
        "MAX_LINEAR_ACCELERATION",
    },
    "AXIS_X": {"MIN_LIMIT", "MAX_LIMIT", "MAX_VELOCITY", "MAX_ACCELERATION"},
    "AXIS_Y": {"MIN_LIMIT", "MAX_LIMIT", "MAX_VELOCITY", "MAX_ACCELERATION"},
    "AXIS_Z": {"MIN_LIMIT", "MAX_LIMIT", "MAX_VELOCITY", "MAX_ACCELERATION"},
    "JOINT_0": {
        "MIN_LIMIT",
        "MAX_LIMIT",
        "MAX_VELOCITY",
        "MAX_ACCELERATION",
        "MIN_FERROR",
        "FERROR",
        "HOME_OFFSET",
        "HOME_SEARCH_VEL",
        "HOME_LATCH_VEL",
        "BACKLASH",
    },
    "JOINT_1": {
        "MIN_LIMIT",
        "MAX_LIMIT",
        "MAX_VELOCITY",
        "MAX_ACCELERATION",
        "MIN_FERROR",
        "FERROR",
        "HOME_OFFSET",
        "HOME_SEARCH_VEL",
        "HOME_LATCH_VEL",
        "BACKLASH",
    },
    "JOINT_2": {
        "MIN_LIMIT",
        "MAX_LIMIT",
        "MAX_VELOCITY",
        "MAX_ACCELERATION",
        "MIN_FERROR",
        "FERROR",
        "HOME_OFFSET",
        "HOME_SEARCH_VEL",
        "HOME_LATCH_VEL",
        "BACKLASH",
    },
}
_INI_ASSIGNMENT = re.compile(
    r"^(?P<indent>\s*)(?P<key>[A-Za-z0-9_]+)(?P<sep>\s*=\s*)"
    r"(?P<value>[-+]?(?:\d+(?:\.\d*)?|\.\d+))(?P<tail>\s*)$"
)


def _format_scaled(value):
    text = "%.6f" % value
    text = text.rstrip("0").rstrip(".")
    return "0" if text in ("", "-0", "+0") else text


def _scale_linear_ini_values(text):
    """Convert machine-unit values in the sim INI from mm to inches."""
    output = []
    section = None
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip().upper()
            output.append(line)
            continue
        keys = _LINEAR_SECTION_KEYS.get(section or "", ())
        body = line[:-1] if line.endswith("\n") else line
        newline = "\n" if line.endswith("\n") else ""
        match = _INI_ASSIGNMENT.match(body)
        if match and match.group("key").upper() in keys:
            scaled = _format_scaled(float(match.group("value")) * _INCH_FACTOR)
            body = "{}{}{}{}{}".format(
                match.group("indent"),
                match.group("key"),
                match.group("sep"),
                scaled,
                match.group("tail"),
            )
        output.append(body + newline)
    return "".join(output)


def _write_inch_vcp_settings(sim_dir):
    """Override linear VCP defaults for the inch sim copy."""
    path = sim_dir / "plasmac" / "custom_config.yml"
    config = yaml.safe_load(path.read_text()) or {}
    settings = config.setdefault("settings", {})
    for name, metric_value in _INCH_VCP_LINEAR_SETTINGS.items():
        settings[name] = {
            "default_value": round(metric_value * _INCH_FACTOR, 6),
            "persistent": True,
        }
    path.write_text(yaml.safe_dump(config, sort_keys=False))


def prepare_sim_dir(root, units="mm"):
    """Create a throwaway copy of the sim config configured for *units*."""
    root = Path(root)
    units = units.lower()
    if units not in ("mm", "inch"):
        raise ValueError("unsupported e2e sim units: %r" % units)

    shutil.copytree(SIM_SOURCE, root / "linuxcnc", dirs_exist_ok=True)
    sim_dir = root / "linuxcnc"
    ini = sim_dir / "plasmac" / "plasmac_sim.ini"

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

    if units == "inch":
        text = text.replace(
            "MACHINE = Monokrom Plasma - Metric XYZ",
            "MACHINE = Monokrom Plasma - Imperial XYZ",
        )
        text = re.sub(
            r"(?m)^LINEAR_UNITS\s*=.*$", "LINEAR_UNITS = inch", text
        )
        text = re.sub(
            r"(?m)^MACHINE\s*=\s*A120\s*$",
            "MACHINE                 = HyperTherm 45",
            text,
        )
        text = re.sub(
            r"(?m)^PRESSURE\s*=\s*bar\s*$",
            "PRESSURE                = psi",
            text,
        )
        text = re.sub(
            r"(?m)^RS274NGC_STARTUP_CODE\s*=.*$",
            "RS274NGC_STARTUP_CODE = o<inch_startup> call",
            text,
        )
        text = text.replace(
            "INCREMENTS = 10mm 5mm 1mm 0.1mm",
            "INCREMENTS = 1in 0.5in 0.1in 0.01in",
        )
        text = _scale_linear_ini_values(text)
        (sim_dir / "plasmac" / "inch_startup.ngc").write_text(
            "o<inch_startup> sub\n"
            "G20\n"
            "G40\n"
            "G49\n"
            "G64P0.1\n"
            "G80\n"
            "G90\n"
            "G92.1\n"
            "G94\n"
            "G97\n"
            "M52P1\n"
            "o<inch_startup> endsub\n"
        )
        _write_inch_vcp_settings(sim_dir)

    ini.write_text(text)
    return sim_dir


@contextmanager
def start_linuxcnc(ini):
    """Run the LinuxCNC plasma sim headless for *ini* and yield its path."""
    ini = Path(ini)
    log_path = ini.parent.parent / "e2e-linuxcnc.log"
    log = open(log_path, "w")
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


@contextmanager
def start_vcp(linuxcnc_sim, state_root):
    """Launch the MonoKrom VCP in-process against the running sim."""
    state = Path(state_root)
    os.environ["XDG_CONFIG_HOME"] = str(state / "config")
    os.environ["XDG_DATA_HOME"] = str(state / "data")
    os.environ["INI_FILE_NAME"] = str(linuxcnc_sim)
    os.environ["CONFIG_DIR"] = str(Path(linuxcnc_sim).parent)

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
    os.chdir(Path(linuxcnc_sim).parent)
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

    process_events(0.2)
    try:
        yield window
    finally:
        process_events(0.1)
        window.close()
        process_events(0.1)
