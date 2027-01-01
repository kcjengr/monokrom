"""Tests for DXF G-code emission and the main-window DxfService."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import ezdxf
import pytest

from monokrom.plasma.dxf.gcode import emit_gcode
from monokrom.plasma.dxf.geometry import Circle, Line, Point
from monokrom.plasma.dxf.model import (
    Contour,
    DxfModel,
    GenerationSettings,
    LayerInfo,
    LeadSettings,
    Operation,
    ProcessSnapshot,
)
from monokrom.plasma.dxf.pipeline import build_toolpath
from monokrom.plasma.dxf_service import DxfService, default_generation_settings, export_path_for
from monokrom.plasma import quickshapes as qs


def _square(x0, y0, x1, y1):
    return [
        Line(Point(x0, y0), Point(x1, y0)),
        Line(Point(x1, y0), Point(x1, y1)),
        Line(Point(x1, y1), Point(x0, y1)),
        Line(Point(x0, y1), Point(x0, y0)),
    ]


def _model(contours):
    return DxfModel(
        source_path="test.dxf",
        source_units="mm",
        machine_metric=True,
        layers=[LayerInfo("CUT", entity_count=len(contours))],
        contours=contours,
        flatten_tolerance=0.05,
    )


def _contour(cid, segments, closed=True, index=0):
    return Contour(
        id=cid,
        layer="CUT",
        segments=segments,
        closed=closed,
        index=index,
        operation=Operation.CUT,
    )


def _process(metric=True, kerf=2.0, feed=1000.0):
    return ProcessSnapshot(
        metric=metric,
        kerf=kerf,
        process_name="Steel 3mm",
        material_code="ms",
        pierce_height=3.2,
        pierce_delay=0.5,
        cut_height=1.5,
        feed_rate=feed,
        thickness=3.0,
        thc_on=1,
        cut_amps=45.0,
        cut_volts=120.0,
        pause_at_end=0.0,
    )


def _simple_toolpath():
    outer = _contour("outer", _square(0, 0, 100, 100), index=0)
    hole = _contour(
        "hole", [Circle(Point(50, 50), 10)], index=1
    )
    model = _model([outer, hole])
    settings = GenerationSettings(
        lead_settings=LeadSettings(
            lead_in_enabled=True,
            lead_in_type=LeadSettings().lead_in_type,
            lead_in_length=4.0,
        )
    )
    return build_toolpath(model, _process(), settings)


def test_emit_gcode_program_structure_and_compensated_marker():
    toolpath = _simple_toolpath()
    lines = emit_gcode(toolpath, _process())
    text = "".join(lines)
    assert "G21" in text
    assert "G40" in text
    assert "G64" in text
    assert "kcomp=1" in text
    assert "(o=0," in text
    assert text.count("M3 $0 S1") == 2
    assert text.count("M5 $0") == 2
    assert "M30" in text
    assert "X" in text and "Y" in text


def test_emit_gcode_full_circle_hole_uses_g3_without_xy():
    toolpath = _simple_toolpath()
    lines = emit_gcode(toolpath, _process())
    circle_lines = [
        line.strip() for line in lines
        if line.lstrip().startswith(("G2 ", "G3 ")) and "I" in line and "J" in line
    ]
    # The hole emits a full-circle G3 with I/J and no X/Y endpoint.
    hole_circle = [
        line for line in circle_lines
        if line.startswith("G3 ") and " X" not in line and " Y" not in line
    ]
    assert len(hole_circle) == 1
    assert "X" not in hole_circle[0]
    assert "Y" not in hole_circle[0]


def test_emit_gcode_outer_profile_is_clockwise_with_round_corners():
    toolpath = _simple_toolpath()
    lines = emit_gcode(toolpath, _process())
    # The outer offset of a square has clockwise corner arcs (G2).
    assert any(line.lstrip().startswith("G2 X") for line in lines)


def test_magic_material_marker_disabled_by_default():
    lines = []
    qs.magic_material(
        kw=1.5, ph=1, pd=0, ch=1, fr=100, mt=2, lines=lines
    )
    assert "kcomp=1" not in "".join(lines)
    lines2 = []
    qs.magic_material(
        kw=1.5, ph=1, pd=0, ch=1, fr=100, mt=2,
        kerf_compensated=True, lines=lines2,
    )
    assert "kcomp=1" in "".join(lines2)


def test_default_generation_settings_units():
    metric = default_generation_settings(True)
    assert metric.lead_settings.lead_in_length == pytest.approx(4.0)
    assert metric.chaining_tolerance == pytest.approx(0.01)
    inch = default_generation_settings(False)
    assert inch.lead_settings.lead_in_length == pytest.approx(4.0 / 25.4)
    assert inch.chaining_tolerance == pytest.approx(0.01 / 25.4)


def test_export_path_for_is_sibling_with_ngc_suffix():
    assert export_path_for("/tmp/parts/Folded Winch Plate.dxf") == Path(
        "/tmp/parts/Folded Winch Plate.ngc"
    )
    assert export_path_for("/tmp/parts/part.v2.DXF") == Path(
        "/tmp/parts/part.v2.ngc"
    )
    assert export_path_for("/tmp/parts/noext") == Path("/tmp/parts/noext.ngc")


class _Value:
    def __init__(self, value):
        self._value = value

    def value(self):
        return self._value


class _Text:
    def __init__(self, text):
        self._text = text

    def text(self):
        return self._text


class _Check:
    def __init__(self, checked):
        self._checked = checked

    def isChecked(self):
        return self._checked


def _mock_mainwindow():
    class Cut:
        material = SimpleNamespace(code="ms")

    mw = SimpleNamespace()
    mw.param_kerfwidth = _Value(2.0)
    mw.param_pierceheight = _Value(3.0)
    mw.param_piercedelay = _Value(0.4)
    mw.param_cutheight = _Value(1.2)
    mw.param_cutfeedrate = _Value(900.0)
    mw.param_cutamps = _Value(40.0)
    mw.param_cutvolts = _Value(110.0)
    mw.param_pauseatend = _Value(0.0)
    mw.param_name = _Text("Steel 3mm")
    mw._material_thickness = 3.0
    mw.thc_enabled = _Check(True)
    mw.process_filter_service = SimpleNamespace(get_current_cut=lambda: [Cut()])
    mw.set_openfile = MagicMock()
    mw.reset_vtk_btns = MagicMock()
    return mw


def test_service_active_process_snapshot():
    mw = _mock_mainwindow()
    service = DxfService(mw)
    process = service.get_active_process(metric=True)
    assert process.metric is True
    assert process.kerf == 2.0
    assert process.feed_rate == 900.0
    assert process.process_name == "Steel 3mm"
    assert process.material_code == "ms"
    assert process.thc_on == 1


def test_service_import_generate_export_and_load(tmp_path):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    doc.modelspace().add_line((0, 0), (20, 0), dxfattribs={"layer": "CUT"})
    doc.modelspace().add_line((20, 0), (20, 10), dxfattribs={"layer": "CUT"})
    doc.modelspace().add_line((20, 10), (0, 10), dxfattribs={"layer": "CUT"})
    doc.modelspace().add_line((0, 10), (0, 0), dxfattribs={"layer": "CUT"})
    dxf_path = tmp_path / "part.dxf"
    doc.saveas(dxf_path)

    mw = _mock_mainwindow()
    service = DxfService(mw)
    result = service.import_file(str(dxf_path), metric=True)
    assert result.error is None
    assert result.model is not None
    lines, toolpath, process = service.generate_lines(result.model)
    assert lines
    assert len(toolpath.cuts) == 1

    export_path = tmp_path / "out.ngc"
    service.export_gcode(lines, str(export_path))
    assert export_path.read_text() == "".join(lines)

    loaded = MagicMock()
    service._load_program = lambda: loaded
    temp_path = service.load_generated(lines)
    assert temp_path.endswith(".ngc")
    loaded.assert_called_once()
    assert loaded.call_args[0][0] == temp_path
    assert loaded.call_args[1]["add_to_recents"] is False
    mw.set_openfile.assert_called_once_with(temp_path)
    mw.reset_vtk_btns.assert_called_once()
    import os

    os.unlink(temp_path)


def test_service_inch_units_use_g20(tmp_path):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 1
    doc.modelspace().add_line((0, 0), (2, 0), dxfattribs={"layer": "CUT"})
    dxf_path = tmp_path / "inch.dxf"
    doc.saveas(dxf_path)

    mw = _mock_mainwindow()
    service = DxfService(mw)
    result = service.import_file(str(dxf_path), metric=False)
    assert result.model is not None
    lines, _, process = service.generate_lines(result.model)
    assert process.metric is False
    assert "G20" in "".join(lines)
    assert "G21" not in "".join(lines)
