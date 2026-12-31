"""Tests for DXF import, units, blocks, layers, and contour chaining."""
import math

import ezdxf
import pytest

from monokrom.plasma.dxf.chain import InputSegment, chain_segments
from monokrom.plasma.dxf.geometry import Arc, Circle, Line, Point, distance, primitive_end, primitive_start
from monokrom.plasma.dxf.importer import import_dxf
from monokrom.plasma.dxf.model import Operation


def _write_doc(tmp_path, doc, name="test.dxf"):
    path = tmp_path / name
    doc.saveas(path)
    return str(path)


def _new_doc(insunits=4):
    doc = ezdxf.new("R2010")
    if insunits is None:
        for key in ("$INSUNITS", "$MEASUREMENT"):
            try:
                del doc.header[key]
            except KeyError:
                pass
    else:
        doc.header["$INSUNITS"] = insunits
    return doc


def test_import_lines_and_layers(tmp_path):
    doc = _new_doc(4)
    msp = doc.modelspace()
    msp.add_line((0, 0), (100, 0), dxfattribs={"layer": "CUT"})
    msp.add_line((100, 0), (100, 50), dxfattribs={"layer": "CUT"})
    msp.add_line((100, 50), (0, 50), dxfattribs={"layer": "CUT"})
    msp.add_line((0, 50), (0, 0), dxfattribs={"layer": "CUT"})
    msp.add_line((0, 0), (20, 20), dxfattribs={"layer": "SLIT"})
    msp.add_text("note", dxfattribs={"layer": "NOTES"})
    path = _write_doc(tmp_path, doc)

    result = import_dxf(path, machine_metric=True)
    assert result.error is None
    model = result.model
    assert model.source_units == "mm"
    layers = {layer.name: layer for layer in model.layers}
    assert layers["CUT"].operation is Operation.CUT
    assert layers["SLIT"].operation is Operation.CUT
    assert layers["NOTES"].operation is Operation.IGNORE
    assert layers["NOTES"].entity_count == 0

    contours = [c for c in model.contours if c.layer == "CUT"]
    assert len(contours) == 1
    assert contours[0].closed is True
    assert len(contours[0].segments) == 4
    assert contours[0].id

    open_contours = [c for c in model.contours if c.layer == "SLIT"]
    assert len(open_contours) == 1
    assert open_contours[0].closed is False

    codes = {w.code for w in model.warnings}
    assert "ignored_entity" in codes


def test_unit_conversion_inch_to_metric_and_metric_to_inch(tmp_path):
    doc = _new_doc(1)  # inch source
    msp = doc.modelspace()
    msp.add_line((0, 0), (1, 0), dxfattribs={"layer": "CUT"})
    path = _write_doc(tmp_path, doc, "inch.dxf")
    result = import_dxf(path, machine_metric=True)
    assert result.model.source_units == "inch"
    line = result.model.contours[0].segments[0]
    assert distance(line.start, Point(0, 0)) < 1e-9
    assert distance(line.end, Point(25.4, 0)) < 1e-9

    doc2 = _new_doc(4)  # mm source
    msp2 = doc2.modelspace()
    msp2.add_line((0, 0), (25.4, 0), dxfattribs={"layer": "CUT"})
    path2 = _write_doc(tmp_path, doc2, "mm.dxf")
    result2 = import_dxf(path2, machine_metric=False)
    assert result2.model.source_units == "mm"
    line2 = result2.model.contours[0].segments[0]
    assert distance(line2.end, Point(1.0, 0)) < 1e-9


def test_explicit_source_units_overrides_header(tmp_path):
    doc = _new_doc(4)
    doc.modelspace().add_line((0, 0), (10, 0), dxfattribs={"layer": "CUT"})
    path = _write_doc(tmp_path, doc)
    result = import_dxf(path, machine_metric=False, source_units="mm")
    line = result.model.contours[0].segments[0]
    assert distance(line.end, Point(10 / 25.4, 0)) < 1e-9


def test_missing_units_requires_choice(tmp_path):
    doc = _new_doc(None)
    doc.modelspace().add_line((0, 0), (10, 0), dxfattribs={"layer": "CUT"})
    path = _write_doc(tmp_path, doc)
    result = import_dxf(path, machine_metric=True)
    assert result.requires_units is True
    assert result.model is None
    result2 = import_dxf(path, machine_metric=True, source_units="mm")
    assert result2.model is not None


def test_measurement_fallback_warns(tmp_path):
    doc = _new_doc(None)
    doc.header["$MEASUREMENT"] = 1
    doc.modelspace().add_line((0, 0), (10, 0), dxfattribs={"layer": "CUT"})
    path = _write_doc(tmp_path, doc)
    result = import_dxf(path, machine_metric=True)
    assert result.model is not None
    assert result.model.source_units == "mm"
    assert any(w.code == "units" for w in result.model.warnings)


def test_lwpolyline_bulge_arc_and_closed_chain(tmp_path):
    doc = _new_doc(4)
    msp = doc.modelspace()
    # Closed polyline with a bulge on the second vertex.
    msp.add_lwpolyline(
        [(0, 0, 0.0), (10, 0, 1.0), (10, 10, 0.0), (0, 10, 0.0)],
        format="xyb",
        close=True,
        dxfattribs={"layer": "CUT"},
    )
    path = _write_doc(tmp_path, doc)
    result = import_dxf(path, machine_metric=True)
    contours = result.model.contours
    assert len(contours) == 1
    assert contours[0].closed
    segments = contours[0].segments
    assert len(segments) == 4
    arcs = [s for s in segments if isinstance(s, Arc)]
    assert len(arcs) == 1
    # A bulge of 1 is a CCW semicircle from (10,0) to (20,0)? Here bulge is
    # attached to (10,0) -> next point (10,10), so the chord is vertical.
    arc = arcs[0]
    assert distance(primitive_start(arc), Point(10, 0)) < 1e-9
    assert distance(primitive_end(arc), Point(10, 10)) < 1e-9
    # Positive bulge follows a CCW arc, which bows to the right of the chord.
    assert arc.center.x == pytest.approx(10.0, abs=1e-6)
    assert arc.center.y == pytest.approx(5.0, abs=1e-6)


def test_circle_arc_and_blocks(tmp_path):
    doc = _new_doc(4)
    msp = doc.modelspace()
    msp.add_circle((50, 50), 10, dxfattribs={"layer": "CUT"})
    msp.add_arc((0, 0), 20, 0, 90, dxfattribs={"layer": "OUTLINE"})
    block = doc.blocks.new(name="PART")
    block.add_line((0, 0), (10, 0))
    block.add_line((10, 0), (10, 10))
    block.add_line((10, 10), (0, 0))
    msp.add_blockref("PART", (100, 100), dxfattribs={"layer": "CUT"})
    path = _write_doc(tmp_path, doc)
    result = import_dxf(path, machine_metric=True)
    model = result.model
    circles = [c for c in model.contours if any(isinstance(s, Circle) for s in c.segments)]
    assert len(circles) == 1
    assert circles[0].closed
    arcs = [
        s for c in model.contours for s in c.segments if isinstance(s, Arc)
    ]
    assert len(arcs) == 1
    assert arcs[0].sweep == pytest.approx(math.pi / 2)
    block_contours = [
        c for c in model.contours
        if c.layer == "CUT" and len(c.segments) == 3 and c.closed
    ]
    assert len(block_contours) == 1
    # Block entities on layer 0 inherit the insert layer.
    assert block_contours[0].source_handles


def test_ignored_and_unsupported_entities_are_warned(tmp_path):
    doc = _new_doc(4)
    msp = doc.modelspace()
    msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "CUT"})
    msp.add_text("hello", dxfattribs={"layer": "NOTES"})
    msp.add_point((1, 1), dxfattribs={"layer": "CUT"})
    msp.add_hatch(color=2, dxfattribs={"layer": "HATCH"})
    path = _write_doc(tmp_path, doc)
    result = import_dxf(path, machine_metric=True)
    messages = " ".join(w.message for w in result.model.warnings)
    assert "TEXT" in messages
    assert "POINT" in messages
    assert "HATCH" in messages


def test_duplicate_lines_are_removed(tmp_path):
    doc = _new_doc(4)
    msp = doc.modelspace()
    msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "CUT"})
    msp.add_line((10, 0), (0, 0), dxfattribs={"layer": "CUT"})
    path = _write_doc(tmp_path, doc)
    result = import_dxf(path, machine_metric=True)
    segments = [s for c in result.model.contours for s in c.segments]
    assert len(segments) == 1
    assert any(w.code == "duplicate_geometry" for w in result.model.warnings)


def test_ellipse_is_flattened(tmp_path):
    doc = _new_doc(4)
    doc.modelspace().add_ellipse((0, 0), major_axis=(20, 0), ratio=0.5, dxfattribs={"layer": "CUT"})
    path = _write_doc(tmp_path, doc)
    result = import_dxf(path, machine_metric=True, flatten_tolerance=0.1)
    contours = result.model.contours
    assert len(contours) == 1
    assert contours[0].closed
    assert all(isinstance(s, Line) for s in contours[0].segments)
    assert len(contours[0].segments) > 10


def test_chain_segments_closes_small_gap_and_warns_on_ambiguity():
    tol = 0.01
    items = [
        InputSegment(Line(Point(0, 0), Point(10, 0)), "a"),
        InputSegment(Line(Point(10, 0), Point(10, 10)), "b"),
        InputSegment(Line(Point(10, 10), Point(0, 10)), "c"),
        InputSegment(Line(Point(0, 10), Point(0, 0.005)), "d"),
    ]
    pieces, warnings = chain_segments(items, tol)
    assert warnings == []
    assert len(pieces) == 1
    assert pieces[0].closed
    assert len(pieces[0].segments) == 5  # closing line added for the small gap

    ambiguous = [
        InputSegment(Line(Point(0, 0), Point(10, 0)), "a"),
        InputSegment(Line(Point(10, 0), Point(20, 0)), "b"),
        InputSegment(Line(Point(10, 0), Point(10, 10)), "c"),
    ]
    pieces, warnings = chain_segments(ambiguous, tol)
    assert warnings
    assert any("Ambiguous" in w for w in warnings)


def test_import_bad_file_returns_error(tmp_path):
    path = tmp_path / "broken.dxf"
    path.write_text("not a dxf")
    result = import_dxf(str(path), machine_metric=True)
    assert result.error
