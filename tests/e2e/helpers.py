"""Shared helpers for the end-to-end UI tests."""

import subprocess
import time


def wait_until(predicate, timeout=10.0, interval=0.05, message=None):
    """Poll ``predicate`` until it returns something truthy or ``timeout`` expires."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    raise TimeoutError(message or "condition not met within %.1f s" % timeout)


def wait_ui(predicate, timeout=10.0, message=None):
    """Like ``wait_until``, but keeps the Qt event loop running while polling.

    Use this for anything driven by Qt signals or timers (MDI queue, HAL
    widgets, dialogs) rather than by a HAL pin alone.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        process_events(0.05)
        result = predicate()
        if result:
            return result
    raise TimeoutError(message or "condition not met within %.1f s" % timeout)


def process_events(duration=0.0, app=None):
    """Let the Qt event loop run for ``duration`` seconds (or one bounded pass).

    ``processEvents`` is given a time budget: some widgets (the VTK backplot)
    re-arm zero-delay timers, and an unbounded call would never return.
    """
    from PySide6.QtCore import QEventLoop
    from PySide6.QtWidgets import QApplication

    app = app or QApplication.instance()
    if app is None:
        return
    deadline = time.monotonic() + duration
    while True:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
        if time.monotonic() >= deadline:
            break
        time.sleep(0.01)


def hal_get(pin_name):
    """Return a HAL pin's value as a string, or None if it does not exist."""
    result = subprocess.run(
        ["halcmd", "getp", pin_name], capture_output=True, text=True
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def hal_get_signal(signal_name):
    """Return a HAL signal's value as a string, or None if it does not exist."""
    result = subprocess.run(
        ["halcmd", "gets", signal_name], capture_output=True, text=True
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def hal_wait(pin_name, expected, timeout=5.0):
    """Wait until a HAL pin equals ``expected`` (string comparison)."""
    return wait_until(
        lambda: hal_get(pin_name) == str(expected),
        timeout=timeout,
        message="%s never became %r" % (pin_name, expected),
    )


def click(vcp, widget_name):
    """Click a named widget in the VCP and let the event loop settle."""
    from PySide6.QtWidgets import QWidget

    widget = vcp.findChild(QWidget, widget_name)
    assert widget is not None, "missing widget %s" % widget_name
    widget.click()
    process_events(0.1)
    return widget


def mdi_send(vcp, command):
    """Type a command into the MDI panel and press SEND."""
    click(vcp, "btnMdiState")
    from PySide6.QtWidgets import QWidget

    entry = vcp.findChild(QWidget, "mdiEntry")
    assert entry is not None
    entry.setText(command)
    click(vcp, "btnMdiSend")


def mdi_move_to(vcp, stat, x, y, timeout=10.0):
    """Move to an absolute machine position via MDI and wait for the axes.

    Uses ``G53`` so the move is independent of whatever WCS offsets or
    rotation an earlier test left behind.
    """
    mdi_send(vcp, "G53 G0 X%s Y%s" % (x, y))

    def arrived():
        stat.poll()
        return abs(stat.position[0] - x) < 0.01 and abs(stat.position[1] - y) < 0.01

    return wait_ui(
        arrived,
        timeout=timeout,
        message="axes did not reach (%s, %s): position=%r"
        % (x, y, stat.position[:2]),
    )


def home_all(vcp, stat, timeout=30):
    """Home every joint through the VCP's HOME ALL button.

    If the machine is already homed this is a no-op: unhoming and re-homing
    the sim's shared switches is unreliable.
    """
    import linuxcnc

    stat.poll()
    if all(stat.homed[:3]):
        return

    # The sim's shared home switches sit at X=1 and Y=0.5, and LinuxCNC
    # refuses to home while they are already closed.
    mdi_move_to(vcp, stat, -1, -1)
    process_events(0.2)

    # Jogging switches motion to teleop mode, which blocks homing.
    cmd = linuxcnc.command()
    cmd.mode(linuxcnc.MODE_MANUAL)
    cmd.teleop_enable(0)
    cmd.wait_complete()
    process_events(0.2)

    click(vcp, "actionbutton_15")
    try:
        wait_ui(
            lambda: (stat.poll() is None) and all(stat.homed[:3]),
            timeout=timeout,
        )
    except TimeoutError as exc:
        stat.poll()
        raise AssertionError(
            "joints did not home: homed=%r motion_mode=%r task_mode=%r "
            "task_state=%r interp=%r exec=%r"
            % (
                stat.homed[:3],
                stat.motion_mode,
                stat.task_mode,
                stat.task_state,
                stat.interp_state,
                stat.exec_state,
            )
        ) from exc
