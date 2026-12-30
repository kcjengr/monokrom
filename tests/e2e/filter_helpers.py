"""Shared helpers for the g-code filter end-to-end tests."""

import linuxcnc

from .helpers import click, process_events, wait_ui


def editor_text(vcp):
    editor = vcp.gcode_editor
    return editor.toPlainText() if hasattr(editor, "toPlainText") else editor.text()


def reset_wcs(vcp):
    from .helpers import mdi_send

    mdi_send(vcp, "G10 L2 P0 X0 Y0 R0")
    mdi_send(vcp, "G54")
    process_events(0.2)


def wait_hal_number(pin, expected, timeout=5):
    from .helpers import hal_get

    def matches():
        value = hal_get(pin)
        if value is None:
            return False
        try:
            return abs(float(value) - expected) < 1e-6
        except ValueError:
            return value == str(expected)

    wait_ui(matches, timeout=timeout, message="%s never became %r" % (pin, expected))


def write_program(path, text):
    path.write_text(text)
    return path


def load_program(vcp, path):
    click(vcp, "btn_load_newest")
    wait_ui(
        lambda: vcp.latest_real_file == str(path),
        timeout=10,
        message="newest file was not loaded",
    )


def wait_loaded_filter_text(vcp, needle, timeout=10):
    wait_ui(
        lambda: needle in editor_text(vcp),
        timeout=timeout,
        message="filtered program did not contain %r" % needle,
    )


def load_and_run(vcp, stat, path, needle):
    load_program(vcp, path)
    wait_loaded_filter_text(vcp, needle)
    click(vcp, "btnAutoState")
    click(vcp, "btn_cycle_start")

    def running():
        stat.poll()
        return stat.interp_state in (
            linuxcnc.INTERP_READING,
            linuxcnc.INTERP_WAITING,
        )

    wait_ui(running, timeout=10, message="filtered program did not start")

    def done():
        stat.poll()
        return stat.interp_state == linuxcnc.INTERP_IDLE

    wait_ui(done, timeout=25, message="filtered program did not finish")
    assert stat.interpreter_errcode == 0, (
        "interpreter rejected filtered program (errcode=%r):\n%s"
        % (stat.interpreter_errcode, editor_text(vcp))
    )
    assert vcp.e2e_dialogs == [], vcp.e2e_dialogs


def wait_position(stat, x, y, timeout=15, tolerance=0.01):
    def arrived():
        stat.poll()
        return (
            abs(stat.position[0] - x) < tolerance
            and abs(stat.position[1] - y) < tolerance
        )

    wait_ui(arrived, timeout=timeout, message="did not reach (%s, %s)" % (x, y))
