"""Load and reload a G-code file through the editor."""

import pytest

from .helpers import click, process_events, wait_ui

pytestmark = pytest.mark.e2e

MARKER = "E2E FILE MARKER"


def _editor_get(editor):
    if hasattr(editor, "toPlainText"):
        return editor.toPlainText()
    return editor.text()


def _editor_set(editor, text):
    if hasattr(editor, "setPlainText"):
        editor.setPlainText(text)
    else:
        editor.setText(text)


def _load_newest(vcp, path):
    click(vcp, "btn_load_newest")
    wait_ui(
        lambda: vcp.latest_real_file == str(path),
        timeout=10,
        message="file was not loaded",
    )


def test_loaded_program_appears_in_editor(vcp, machine_on, nc_files):
    path = nc_files / "fileops.ngc"
    path.write_text("G21 G90\n(%s)\nG0 X1 Y1\nM2\n" % MARKER)
    _load_newest(vcp, path)

    wait_ui(
        lambda: MARKER in _editor_get(vcp.gcode_editor),
        timeout=10,
        message="editor did not show the loaded program",
    )


def test_reload_restores_from_disk(vcp, machine_on, nc_files):
    path = nc_files / "reload.ngc"
    path.write_text("G21 G90\n(%s)\nG0 X2 Y2\nM2\n" % MARKER)
    _load_newest(vcp, path)

    editor = vcp.gcode_editor
    wait_ui(
        lambda: MARKER in _editor_get(editor),
        timeout=10,
        message="editor did not show the loaded program",
    )

    _editor_set(editor, "G21 G90\nG0 X9 Y9\nM2\n")
    process_events(0.1)
    click(vcp, "btn_reload")

    wait_ui(
        lambda: MARKER in _editor_get(editor),
        timeout=10,
        message="reload did not restore the file from disk",
    )


@pytest.mark.skip(
    reason="GCodeEditor.saveFile() is not exposed to Python in this build; "
    "the QUiLoader widget is wrapped as QPlainTextEdit"
)
def test_save_writes_editor_content(vcp, machine_on, nc_files):
    pass
