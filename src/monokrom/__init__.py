#!/usr/bin/env python
import os
import shutil
import sys
# Force PySide6 before any Qt-touching import (qtpy defaults to PyQt5 if both are installed)
os.environ.setdefault('QT_API', 'pyside6')
# Force OpenGL RHI backend for Qt Quick before any Qt context is created.
# Without this Qt6 defaults to Vulkan/Metal which causes a black screen +
# white triangle error indicator when those backends are unavailable.
os.environ.setdefault('QSG_RHI_BACKEND', 'opengl')
import qtpyvcp
#import pydevd;pydevd.settrace()

"""Main entry point for MyVCP.

This module contains the code necessary to be able to launch QControl
directly from the command line, without using qtpyvcp. It handles
parsing command line args and starting the main application.

Example:
    Assuming the dir this file is located in is on the PATH, you can
    launch MyVCP by saying::

        $ myvcp --ini=/path/to/config.ini [options ...]

    Run with the --help option to print a full list of options.

"""


cmd_doc = """
{vcp_name} - A QtPyVCP based Virtual Control Panel for LinuxCNC.

Usage:
  {vcp_cmd} --ini INI [options]
  {vcp_cmd} setup --from-config <path> [options]
  {vcp_cmd} --install-sim
  {vcp_cmd} (-h | --help)
  {vcp_cmd} (-v | --version)
  {vcp_cmd} (-i | --info)

Required Arguments:
  --ini INI            Path to INI file, relative to ~/linuxcnc/configs.

Setup Command:
  Convert a qtplasmac configuration (from StepConf/PnCconf) to MonoKrom.
  --from-config <path>   Path to the qtplasmac config directory
  --output-dir <path>    Output directory (default: monokrom_<source>)
  --auto                 Non-interactive, accept defaults

Commands:
  --install-sim        Installs LinuxCNC configs, data files etc. in the correct
                        locations. This should always be run after updating.

Display  Options:
  --theme THEME        The Qt theme to use, defaults to system theme.
  --stylesheet STYLESHEET
                        Path to QSS file containing styles to be applied
                        to specific Qt and/or QtPyVCP widget classes.
  --size WIDTHxHEIGHT  Initial size of the window in pixels.
  --position XPOSxYPOS
                        Initial position of the window, specified as the
                        coordinates of the top left corner of the window
                        relative to the top left corner of the screen.
  --fullscreen BOOL    Flag to start with window fullscreen.
  --maximize BOOL      Flag to start with window maximized.
  --hide-menu-bar      Hides the menu bar, if present.
  --hide-status-bar    Hides the status bar, if present.
  --hide-cursor        Hide the mouse cursor.
  --confirm-exit BOOL  Whether to show dialog to confirm exit.

Application Options:
  --log-level=(DEBUG | INFO | WARN | ERROR | CRITICAL)
                        Sets the log level. Default INFO.
  --config-file PATH   Specify the YML config file relative to $CONFIG_DIR.
  --log-file PATH      Specify the log file relative to $CONFIG_DIR.
  --qt-api (pyqt5 | pyqt | pyside2 | pyside)
                        Specify the Qt Python binding to use.
  --perfmon            Monitor and log system performance.
  --develop            Development mode. Enables live reloading of QSS styles.
  --command_line_args <args>...
                        Additional args passed to the QtApplication.

General Options:
  -h --help            Show this help and exit.
  -v --version         Show version and exit.
  -i --info            Show system info and exit.

Note:
  When specifying {vcp_name} in the INI using [DISPLAY]DISPLAY={vcp_cmd} [...]
  the --ini parameter will be passed by the linuxcnc startup script so does
  not need to be specified.

"""

__version__ = '0.0.1'

VCP_DIR = os.path.realpath(os.path.dirname(__file__))
sys.path.append(VCP_DIR)

# Where the sim configs are: in a source checkout, a user install, or the Debian package.
SIM_CONFIG_DIRS = (
    os.path.realpath(os.path.join(VCP_DIR, '../../linuxcnc')),
    os.path.expanduser('~/.local/share/monokrom/linuxcnc'),
    '/usr/share/monokrom/linuxcnc',
)


def find_sim_configs():
    """Return the directory that holds the sim configs, or None."""
    return next((path for path in SIM_CONFIG_DIRS if os.path.isdir(path)), None)


def copy_if_newer(src, dst):
    """Copy a file unless the one that is already there is as new or newer."""
    if not os.path.exists(dst) or os.path.getmtime(src) > os.path.getmtime(dst):
        shutil.copy2(src, dst)


def main(machine_type='plasma', opts=None):

    # Must be called BEFORE QApplication is created.
    # Qt6 defaults to RHI/Vulkan which causes a black screen + white triangle
    # on systems that don't have Vulkan; force OpenGL instead.
    try:
        from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.OpenGL)
    except Exception as _e:
        import sys
        print(f"[monokrom] WARNING: could not set OpenGL graphics API: {_e}", file=sys.stderr)
    if opts is None:
        from qtpyvcp.utilities.opt_parser import parse_opts
        opts = parse_opts(doc=cmd_doc,
                          vcp_cmd='monokrom_{}'.format(machine_type),
                          vcp_name='Monokrom {}'.format(machine_type.capitalize()),
                          vcp_version=__version__)

        if opts.install_sim:
            src = find_sim_configs()
            if src is None:
                print("The sim configs were not found. Looked in: " + ", ".join(SIM_CONFIG_DIRS), file=sys.stderr)
                sys.exit(1)

            shutil.copytree(src, os.path.expanduser('~/linuxcnc'),
                            copy_function=copy_if_newer, dirs_exist_ok=True)
            print("Successfully copied sim configs to ~/linuxcnc.")
            return

    # choose the right config file for the machine type
    config_file = os.path.join(VCP_DIR, machine_type, 'config.yml')

    qtpyvcp.run_vcp(opts, config_file)


if __name__ == '__main__':
    main()
