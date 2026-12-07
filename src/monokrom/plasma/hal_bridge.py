"""Thin HAL/LinuxCNC communication bridge for dependency injection."""


def _default_cmd():
    """Return QtPyVCP's command channel.

    Imported lazily because ``qtpyvcp.actions.machine_actions`` touches the
    status plugin at import time, which is not available in some test/designer
    environments.
    """
    from qtpyvcp.actions.machine_actions import CMD
    return CMD


class HALBridge:
    """Wraps all LinuxCNC/HAL/MDI communication in a single injectable class.

    Production code passes real dependencies. Test code passes mocks.

    qtpyvcp imports are deferred to method level because importing
    qtpyvcp.actions.machine_actions pulls in STATUS which is None when
    LinuxCNC isn't running (breaks test collection).
    """

    def __init__(self, cnchal=None, issue_mdi_fn=None, cmd=None):
        self._cnchal = cnchal
        self._issue_mdi = issue_mdi_fn
        self._cmd = cmd

    # -- HAL pin reads/writes ------------------------------------------------

    def get_value(self, pin_name: str):
        """Return the current value of a HAL pin."""
        if self._cnchal is not None:
            return self._cnchal.get_value(pin_name)
        import hal
        return hal.get_value(pin_name)

    def set_p(self, pin_name: str, value):
        """Set a HAL pin to *value* (string or numeric)."""
        if self._cnchal is not None:
            self._cnchal.set_p(pin_name, value)
        else:
            import hal
            hal.set_p(pin_name, value)

    # -- MDI commands --------------------------------------------------------

    def send_mdi(self, gcode: str):
        """Queue an MDI command for LinuxCNC.

        Returns:
            bool: True if command was queued, False if machine not ready.
        """
        if self._issue_mdi is not None:
            return self._issue_mdi(gcode)
        from qtpyvcp.actions.machine_actions import issue_mdi
        return issue_mdi(gcode)

    def wait_complete(self):
        """Block until the last LinuxCNC command finishes.

        The fallback deliberately uses QtPyVCP's command channel because
        ``issue_mdi()`` sends commands through that same channel. Creating a
        fresh ``linuxcnc.command()`` here would wait on a different serial
        number and could return before the MDI command has completed.
        """
        if self._cmd is not None:
            self._cmd.wait_complete()
        else:
            _default_cmd().wait_complete()

    def check_error(self):
        """Poll LinuxCNC status and return interpreter error code.

        Returns:
            int: 0=Ok, 1=Exit, 2=Finished, 3=Endfile, 4=File not open, 5=Error
        """
        from qtpyvcp.plugins import getPlugin
        STATUS = getPlugin("status")
        STATUS.stat.poll()
        return STATUS.stat.interpreter_errcode

    # -- Convenience helpers -------------------------------------------------

    def set_offset(self, axis: str, value: float | int):
        """Set an axis virtual offset (eoffset)."""
        self.set_p(f'axis.{axis}.eoffset', str(value))

    def get_eoffset(self, axis: str):
        """Get the current eoffset for an axis."""
        return self.get_value(f'axis.{axis}.eoffset')

    def set_offsets(self, x: float | int = 0, y: float | int = 0):
        """Reset X/Y virtual offsets (common pattern in recovery/consumable)."""
        self.set_p('plasmac.x-offset', f'{x:.0f}')
        self.set_p('plasmac.y-offset', f'{y:.0f}')
