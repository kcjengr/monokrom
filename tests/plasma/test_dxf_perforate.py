"""Unit tests for perforation layout calculations and cut style data."""
import re

import ezdxf
import pytest

from monokrom.plasma.dxf.gcode import emit_gcode
from monokrom.plasma.dxf.geometry import Line, Point, primitive_length
from monokrom.plasma.dxf.model import (
    Contour,
    ContourOverride,
    CutStyle,
    CutStyleOverride,
    DxfModel,
    LayerInfo,
    LeadSettings,
    Operation,
    PerforatePlacement,
    PerforateSettings,
    ProcessSnapshot,
    Role,
)
from monokrom.plasma.dxf.perforate import (
    calculate_layout,
    default_cut_count,
    perforate_segments,
    perforation_gaps,
    segments_length,
)
from monokrom.plasma.dxf.pipeline import build_toolpath
from monokrom.plasma.dxf.project import SidecarData, load_sidecar
from monokrom.plasma.dxf.serialize import override_from_dict, override_to_dict
from monokrom.plasma.dxf.settings import default_generation_settings
from monokrom.plasma.dxf.workspace import DxfWorkspaceState


def test_default_cut_count_matches_gap_closest_to_cut_size():
    # T=100, L=20, Center: N=1 gap=40, N=3 gap=10 -> N=3 closest.
    assert default_cut_count(100.0, 20.0, PerforatePlacement.CENTER) == 3
    # T=200, L=20: N=5 gives gap 16.67 (closest to 20).
    assert default_cut_count(200.0, 20.0, PerforatePlacement.CENTER) == 5
    # Ends supports all counts; T=100, L=20: N=3 gap=20 is exact.
    assert default_cut_count(100.0, 20.0, PerforatePlacement.ENDS) == 3
    assert default_cut_count(10.0, 20.0) == 0


def test_center_layout_odd_count_and_even_parity_adjustment():
    layout = calculate_layout(100.0, 20.0, 3, PerforatePlacement.CENTER)
    assert layout.count == 3
    assert layout.gap == pytest.approx(10.0)
    assert layout.warnings == []
    starts_ends = [(s * 100.0, e * 100.0) for s, e in layout.runs]
    assert starts_ends == pytest.approx([(10.0, 30.0), (40.0, 60.0), (70.0, 90.0)])

    adjusted = calculate_layout(100.0, 20.0, 4, PerforatePlacement.CENTER)
    assert adjusted.count == 3  # nearest valid odd with gap closest to 20
    assert adjusted.warnings == []  # parity adjustment is silent
    assert adjusted.parity_adjusted is True
    assert adjusted.count_changed is True


def test_ends_layout_and_single_cut_centered():
    layout = calculate_layout(100.0, 20.0, 3, PerforatePlacement.ENDS)
    assert layout.gap == pytest.approx(20.0)
    runs = [(s * 100.0, e * 100.0) for s, e in layout.runs]
    assert runs == pytest.approx([(0.0, 20.0), (40.0, 60.0), (80.0, 100.0)])

    single = calculate_layout(100.0, 20.0, 1, PerforatePlacement.ENDS)
    assert single.count == 1
    assert single.gap == pytest.approx(40.0)
    assert single.runs[0] == pytest.approx((0.4, 0.6))

    two = calculate_layout(100.0, 20.0, 2, PerforatePlacement.ENDS)
    assert two.gap == pytest.approx(60.0)
    assert two.runs[0] == pytest.approx((0.0, 0.2))
    assert two.runs[1] == pytest.approx((0.8, 1.0))


def test_overflow_clamps_count_and_warns():
    layout = calculate_layout(100.0, 20.0, 10, PerforatePlacement.ENDS)
    assert layout.count == 4
    assert layout.count_changed is True
    assert layout.warnings and "adjusted" in layout.warnings[0]
    assert layout.gap == pytest.approx((100.0 - 80.0) / 3.0)

    center = calculate_layout(100.0, 20.0, 9, PerforatePlacement.CENTER)
    assert center.count == 3
    assert center.count_changed is True
    assert center.warnings


def test_no_valid_layout_disables_cut_and_warns():
    layout = calculate_layout(20.0, 20.0, 1, PerforatePlacement.CENTER)
    assert layout.count == 0
    assert layout.runs == []
    assert layout.warnings
    too_big = calculate_layout(10.0, 20.0, 1, PerforatePlacement.ENDS)
    assert too_big.count == 0
    assert too_big.warnings


def test_perforate_segments_slices_open_contour():
    segments = [Line(Point(0, 0), Point(100, 0))]
    layout = calculate_layout(100.0, 20.0, 3, PerforatePlacement.CENTER)
    runs = perforate_segments(segments, layout)
    assert len(runs) == 3
    lengths = [segments_length(run) for run in runs]
    assert lengths == pytest.approx([20.0, 20.0, 20.0])
    starts = [run[0].start.x for run in runs]
    ends = [run[-1].end.x for run in runs]
    assert starts == pytest.approx([10.0, 40.0, 70.0])
    assert ends == pytest.approx([30.0, 60.0, 90.0])
    assert sum(primitive_length(seg) for seg in segments) == pytest.approx(100.0)
    gaps = perforation_gaps(segments, layout)
    assert len(gaps) == 4
    assert [segments_length(gap) for gap in gaps] == pytest.approx(
        [10.0, 10.0, 10.0, 10.0]
    )


def test_cut_style_override_serialization(tmp_path):
    override = ContourOverride(
        cut_style=CutStyleOverride(
            style=CutStyle.PERFORATE,
            perforate=PerforateSettings(
                cut_size=12.5,
                cut_count=4,
                placement=PerforatePlacement.ENDS,
            ),
        )
    )
    data = override_to_dict(override)
    assert data["cut_style"]["style"] == "perforate"
    parsed = override_from_dict(data)
    assert parsed is not None
    assert parsed.cut_style.style is CutStyle.PERFORATE
    assert parsed.cut_style.perforate.cut_size == 12.5
    assert parsed.cut_style.perforate.cut_count == 4
    assert parsed.cut_style.perforate.placement is PerforatePlacement.ENDS

    # An explicit Normal Cut override is preserved so it can override a layer
    # default; inheritance is represented by cut_style=None.
    normal = ContourOverride(cut_style=CutStyleOverride())
    normal_data = override_to_dict(normal)
    assert normal_data["cut_style"]["style"] == "normal"
    normal_parsed = override_from_dict(normal_data)
    assert normal_parsed is not None
    assert normal_parsed.cut_style.style is CutStyle.NORMAL
    assert override_from_dict({}) is None


def _open_model(length=100.0):
    contour = Contour(
        id="slit",
        layer="CUT",
        segments=[Line(Point(0, 0), Point(length, 0))],
        closed=False,
        index=0,
        operation=Operation.CUT,
    )
    return DxfModel(
        source_path="test.dxf",
        source_units="mm",
        machine_metric=True,
        layers=[LayerInfo("CUT", entity_count=1)],
        contours=[contour],
    )


def _perforate_override(count=3, cut_size=20.0, placement=PerforatePlacement.CENTER):
    return ContourOverride(
        cut_style=CutStyleOverride(
            style=CutStyle.PERFORATE,
            perforate=PerforateSettings(
                cut_size=cut_size, cut_count=count, placement=placement
            ),
        )
    )


def test_pipeline_splits_perforated_open_contour_without_leads():
    process = ProcessSnapshot(metric=True, kerf=2.0)
    settings = default_generation_settings(True)
    settings.lead_settings = LeadSettings(lead_in_enabled=True)
    toolpath = build_toolpath(
        _open_model(100.0),
        process,
        settings,
        overrides={"slit": _perforate_override(3)},
    )
    assert len(toolpath.cuts) == 1
    cut = toolpath.cuts[0]
    assert cut.cut_style is CutStyle.PERFORATE
    assert cut.cut_runs is not None and len(cut.cut_runs) == 3
    assert cut.cut_gaps is not None and len(cut.cut_gaps) == 4
    assert cut.perforate_count == 3
    assert cut.perforate_gap == pytest.approx(10.0)
    assert cut.lead_in is None and cut.lead_out is None
    assert not toolpath.warnings

    text = "".join(emit_gcode(toolpath, process))
    assert text.count("M3 $0 S1") == 3
    assert text.count("M5 $0") == 3
    # Each torch cycle starts with a rapid to the cut section start.
    rapids = re.findall(r"G0 X([-0-9.]+) Y([-0-9.]+)", text)
    assert [float(x) for x, _ in rapids] == pytest.approx([10.0, 40.0, 70.0])
    cuts = re.findall(r"G1 X([-0-9.]+) Y([-0-9.]+)", text)
    assert [float(x) for x, _ in cuts] == pytest.approx([30.0, 60.0, 90.0])


def test_pipeline_perforation_clamps_and_warns():
    process = ProcessSnapshot(metric=True, kerf=2.0)
    settings = default_generation_settings(True)
    toolpath = build_toolpath(
        _open_model(100.0),
        process,
        settings,
        overrides={"slit": _perforate_override(10)},
    )
    cut = toolpath.cuts[0]
    assert cut.perforate_count == 3
    assert any(w.code == "perforation" for w in toolpath.warnings)


def test_pipeline_perforation_no_valid_layout_skips_contour():
    process = ProcessSnapshot(metric=True, kerf=2.0)
    settings = default_generation_settings(True)
    toolpath = build_toolpath(
        _open_model(10.0),
        process,
        settings,
        overrides={"slit": _perforate_override(1, cut_size=20.0)},
    )
    assert toolpath.cuts == []
    assert any(w.code == "perforation" for w in toolpath.warnings)


def test_pipeline_perforation_falls_back_for_closed_contour():
    process = ProcessSnapshot(metric=True, kerf=2.0)
    settings = default_generation_settings(True)
    settings.lead_settings = LeadSettings(lead_in_enabled=False)
    closed = Contour(
        id="closed",
        layer="CUT",
        segments=[
            Line(Point(0, 0), Point(50, 0)),
            Line(Point(50, 0), Point(50, 50)),
            Line(Point(50, 50), Point(0, 50)),
            Line(Point(0, 50), Point(0, 0)),
        ],
        closed=True,
        index=0,
        operation=Operation.CUT,
    )
    model = DxfModel(
        source_path="test.dxf",
        source_units="mm",
        machine_metric=True,
        layers=[LayerInfo("CUT", entity_count=1)],
        contours=[closed],
    )
    toolpath = build_toolpath(
        model, process, settings, overrides={"closed": _perforate_override(3)}
    )
    assert len(toolpath.cuts) == 1
    assert toolpath.cuts[0].cut_style is CutStyle.NORMAL
    assert toolpath.cuts[0].cut_runs is None
    assert any(w.code == "perforation_closed" for w in toolpath.warnings)


def _write_open_dxf(tmp_path, name="slit.dxf", length=100.0):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    doc.modelspace().add_line(
        (0, 0), (length, 0), dxfattribs={"layer": "CUT"}
    )
    path = tmp_path / name
    doc.saveas(path)
    return path


def test_state_default_perforate_and_count_sync(tmp_path):
    path = _write_open_dxf(tmp_path)
    presets = tmp_path / "presets.json"
    state = DxfWorkspaceState(presets_path=presets)
    state.load_file(
        str(path),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    contour_id = state.model.contours[0].id
    defaults = state.default_perforate_settings(contour_id)
    assert defaults is not None
    assert defaults.cut_size == pytest.approx(20.0)
    assert defaults.placement is PerforatePlacement.CENTER
    assert defaults.cut_count == 3

    state.set_cut_style(
        contour_id,
        CutStyleOverride(
            style=CutStyle.PERFORATE,
            perforate=PerforateSettings(
                cut_size=20.0,
                cut_count=4,
                placement=PerforatePlacement.CENTER,
            ),
        ),
    )
    override = state.current_override(contour_id)
    # Even count adjusted silently to the best odd count (3), field updated.
    assert override.cut_style.perforate.cut_count == 3
    assert not [
        w for w in state.toolpath.warnings if w.code == "perforation"
    ]
    layout = state.perforation_layouts[contour_id]
    assert layout.count == 3
    assert layout.gap == pytest.approx(10.0)
    assert "".join(state.generate_lines()).count("M3 $0 S1") == 3

    # Overflowing count clamps and warns, and the override count is updated.
    state.set_perforate_settings(
        contour_id,
        PerforateSettings(
            cut_size=20.0,
            cut_count=10,
            placement=PerforatePlacement.CENTER,
        ),
    )
    assert state.current_override(contour_id).cut_style.perforate.cut_count == 3
    assert any(w.code == "perforation" for w in state.toolpath.warnings)

    data, warnings, error = load_sidecar(str(path))
    assert error is None
    assert data.contours[contour_id].cut_style.perforate.cut_count == 3


def test_state_perforate_too_short_disables_cut_with_warning(tmp_path):
    path = _write_open_dxf(tmp_path, length=10.0)
    state = DxfWorkspaceState(presets_path=tmp_path / "presets.json")
    state.load_file(
        str(path),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    contour_id = state.model.contours[0].id
    state.set_perforate_settings(
        contour_id,
        PerforateSettings(
            cut_size=20.0,
            cut_count=1,
            placement=PerforatePlacement.CENTER,
        ),
    )
    assert state.current_override(contour_id).cut_style.perforate.cut_count == 0
    assert state.toolpath.cuts == []
    assert any(w.code == "perforation" for w in state.toolpath.warnings)
    assert "M3 $0 S1" not in "".join(state.generate_lines())


def test_state_default_perforate_converts_20mm_for_inch(tmp_path):
    path = tmp_path / "inch.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 1
    doc.modelspace().add_line((0, 0), (4, 0), dxfattribs={"layer": "CUT"})
    doc.saveas(path)
    state = DxfWorkspaceState(presets_path=tmp_path / "presets.json")
    state.load_file(
        str(path),
        metric=False,
        process=ProcessSnapshot(metric=False, kerf=0.06),
    )
    contour_id = state.model.contours[0].id
    defaults = state.default_perforate_settings(contour_id)
    assert defaults is not None
    expected_cut = 20.0 / 25.4
    assert defaults.cut_size == pytest.approx(expected_cut)
    assert defaults.cut_count == default_cut_count(
        4.0, expected_cut, PerforatePlacement.CENTER
    )
    assert defaults.placement is PerforatePlacement.CENTER


def test_state_closed_contour_has_no_perforate_default(tmp_path):
    path = tmp_path / "closed.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    for a, b in (
        ((0, 0), (50, 0)),
        ((50, 0), (50, 50)),
        ((50, 50), (0, 50)),
        ((0, 50), (0, 0)),
    ):
        msp.add_line(a, b, dxfattribs={"layer": "CUT"})
    doc.saveas(path)
    state = DxfWorkspaceState(presets_path=tmp_path / "presets.json")
    state.load_file(
        str(path),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    contour_id = state.model.contours[0].id
    assert state.default_perforate_settings(contour_id) is None


def test_sidecar_roundtrip_with_cut_style(tmp_path):
    from monokrom.plasma.dxf.project import load_sidecar, save_sidecar

    path = str(tmp_path / "part.dxf")
    data = SidecarData(
        contours={
            "c1": ContourOverride(
                cut_style=CutStyleOverride(
                    style=CutStyle.PERFORATE,
                    perforate=PerforateSettings(cut_size=20.0, cut_count=3),
                )
            )
        }
    )
    assert save_sidecar(path, data) is None
    loaded, warnings, error = load_sidecar(path)
    assert error is None and warnings == []
    assert loaded.contours["c1"].cut_style.perforate.cut_count == 3
