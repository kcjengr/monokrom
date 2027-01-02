"""Unit tests for perforation layout calculations and cut style data."""
import pytest

from monokrom.plasma.dxf.geometry import Line, Point, primitive_length
from monokrom.plasma.dxf.model import (
    ContourOverride,
    CutStyle,
    CutStyleOverride,
    PerforatePlacement,
    PerforateSettings,
)
from monokrom.plasma.dxf.perforate import (
    calculate_layout,
    default_cut_count,
    perforate_segments,
    segments_length,
)
from monokrom.plasma.dxf.project import SidecarData
from monokrom.plasma.dxf.serialize import override_from_dict, override_to_dict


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

    # Normal cut style is considered empty and is not serialized.
    normal = ContourOverride(cut_style=CutStyleOverride())
    assert override_to_dict(normal) == {}
    assert override_from_dict({}) is None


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
