"""Transform panel: tiling, mirroring, flip, scale and rotation."""

import re

import pytest

from .helpers import click, hal_get, process_events, wait_ui

pytestmark = pytest.mark.e2e


def _editor_text(vcp):
    editor = vcp.gcode_editor
    return editor.toPlainText() if hasattr(editor, "toPlainText") else editor.text()


def _wait_header(vcp, pattern, timeout=10):
    regex = re.compile(pattern)
    wait_ui(
        lambda: regex.search(_editor_text(vcp)),
        timeout=timeout,
        message="preprocessed header did not match %r" % pattern,
    )


def _wait_hal(pin, expected, timeout=5):
    def matches():
        value = hal_get(pin)
        if value is None:
            return False
        try:
            return abs(float(value) - expected) < 1e-6
        except ValueError:
            return value == str(expected)

    wait_ui(matches, timeout=timeout, message="%s never became %r" % (pin, expected))


def _load_program(vcp, nc_files):
    path = nc_files / "transform.ngc"
    path.write_text("G21 G90\nG0 X10 Y0\nG1 X20 Y0\nG1 X20 Y10\nM2\n")
    click(vcp, "btn_load_newest")
    wait_ui(
        lambda: vcp.latest_real_file == str(path),
        timeout=10,
        message="transform program was not loaded",
    )
    return path


def test_transform_controls_reach_hal(vcp, machine_on):
    vcp.gcode_mirror.setChecked(True)
    _wait_hal("qtpyvcp.gcode-mirror.checked", "TRUE")
    vcp.gcode_mirror.setChecked(False)
    _wait_hal("qtpyvcp.gcode-mirror.checked", "FALSE")

    vcp.gcode_flip.setChecked(True)
    _wait_hal("qtpyvcp.gcode-flip.checked", "TRUE")
    vcp.gcode_flip.setChecked(False)
    _wait_hal("qtpyvcp.gcode-flip.checked", "FALSE")

    vcp.tile_columns.setValue(2)
    _wait_hal("qtpyvcp.tile-columns.out", 2)
    vcp.tile_columns.setValue(1)
    _wait_hal("qtpyvcp.tile-columns.out", 1)

    vcp.tile_rows.setValue(3)
    _wait_hal("qtpyvcp.tile-rows.out", 3)
    vcp.tile_rows.setValue(1)
    _wait_hal("qtpyvcp.tile-rows.out", 1)

    vcp.gcode_scale.setValue(2.0)
    _wait_hal("qtpyvcp.gcode-scale.out", 2.0)
    vcp.gcode_scale.setValue(1.0)
    _wait_hal("qtpyvcp.gcode-scale.out", 1.0)

    vcp.gcode_rotation.setValue(45.0)
    _wait_hal("qtpyvcp.gcode-rotation.out", 45.0)
    vcp.gcode_rotation.setValue(0.0)
    _wait_hal("qtpyvcp.gcode-rotation.out", 0.0)


def test_transform_values_reach_preprocessor(vcp, machine_on, nc_files):
    click(vcp, "btn_transform")
    _load_program(vcp, nc_files)

    _wait_header(vcp, r"#<shape_mirror> = 1")
    _wait_header(vcp, r"#<shape_flip> = 1")

    vcp.gcode_mirror.setChecked(True)
    click(vcp, "btn_transform_apply")
    _wait_header(vcp, r"#<shape_mirror> = -1")

    vcp.gcode_mirror.setChecked(False)
    click(vcp, "btn_transform_apply")
    _wait_header(vcp, r"#<shape_mirror> = 1")

    vcp.gcode_flip.setChecked(True)
    click(vcp, "btn_transform_apply")
    _wait_header(vcp, r"#<shape_flip> = -1")
    vcp.gcode_flip.setChecked(False)
    click(vcp, "btn_transform_apply")

    vcp.tile_columns.setValue(2)
    click(vcp, "btn_transform_apply")
    _wait_header(vcp, r"#<array_columns> = 2")
    vcp.tile_columns.setValue(1)
    click(vcp, "btn_transform_apply")
    _wait_header(vcp, r"#<array_columns> = 1")

    vcp.gcode_scale.setValue(2.0)
    click(vcp, "btn_transform_apply")
    _wait_header(vcp, r"#<blk_scale> = 2(\.0+)?")
    vcp.gcode_scale.setValue(1.0)
    click(vcp, "btn_transform_apply")

    vcp.gcode_rotation.setValue(45.0)
    click(vcp, "btn_transform_apply")
    _wait_header(vcp, r"#<shape_angle> = 45(\.0+)?")
    vcp.gcode_rotation.setValue(0.0)
    click(vcp, "btn_transform_apply")
    process_events(0.1)
