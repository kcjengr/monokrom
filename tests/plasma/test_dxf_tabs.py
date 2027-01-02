"""Tab placement data model, state, and persistence tests."""
import ezdxf
import pytest

from monokrom.plasma.dxf.geometry import Circle, Point
from monokrom.plasma.dxf.model import (
    Contour,
    ContourOverride,
    CutStyle,
    DxfModel,
    LayerInfo,
    LeadSettings,
    LeadType,
    Operation,
    ProcessSnapshot,
    Role,
)
from monokrom.plasma.dxf.pipeline import build_toolpath
from monokrom.plasma.dxf.settings import default_generation_settings
from monokrom.plasma.dxf.perforate import segments_length
from monokrom.plasma.dxf.presets import load_presets
from monokrom.plasma.dxf.project import load_sidecar
from monokrom.plasma.dxf.workspace import DxfWorkspaceState


def _write_dxf(tmp_path):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    for a, b in (
        ((0, 0), (100, 0)),
        ((100, 0), (100, 100)),
        ((100, 100), (0, 100)),
        ((0, 100), (0, 0)),
    ):
        msp.add_line(a, b, dxfattribs={"layer": "CUT"})
    for a, b in (
        ((30, 30), (70, 30)),
        ((70, 30), (70, 70)),
        ((70, 70), (30, 70)),
        ((30, 70), (30, 30)),
    ):
        msp.add_line(a, b, dxfattribs={"layer": "CUT"})
    msp.add_line((0, 0), (20, 20), dxfattribs={"layer": "SLIT"})
    path = tmp_path / "tabs.dxf"
    doc.saveas(path)
    return path


def _load_state(tmp_path, presets_path=None):
    path = _write_dxf(tmp_path)
    state = DxfWorkspaceState(
        presets_path=presets_path or tmp_path / "presets.json"
    )
    result = state.load_file(
        str(path),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    assert result.model is not None
    return state, path


def test_tab_state_undo_reverse_persistence_and_presets(tmp_path):
    presets_path = tmp_path / "presets.json"
    state, path = _load_state(tmp_path, presets_path)
    outer = next(c for c in state.model.contours if c.role is Role.OUTER)
    slit = next(c for c in state.model.contours if not c.closed)
    assert not state.add_tab(slit.id, 0.5)

    assert state.add_tab(outer.id, 0.65)
    assert state.add_tab(outer.id, 0.25)
    assert state.current_override(outer.id).tabs == pytest.approx([0.25, 0.65])
    assert state.set_tab_leads(outer.id, True)
    assert state.current_override(outer.id).tab_leads is True

    # Reverse mirrors tab fractions to keep them at the same physical points.
    state.reverse_contour(outer.id)
    assert state.current_override(outer.id).reversed is True
    assert state.current_override(outer.id).tabs == pytest.approx([0.35, 0.75])
    assert state.undo()
    assert state.current_override(outer.id).tabs == pytest.approx([0.25, 0.65])
    assert state.current_override(outer.id).reversed is False
    assert state.redo()
    assert state.current_override(outer.id).tabs == pytest.approx([0.35, 0.75])

    state.undo()
    state.move_tab(outer.id, 0, 0.1)
    assert state.current_override(outer.id).tabs == pytest.approx([0.1, 0.65])
    assert state.remove_tab(outer.id, 1)
    assert state.current_override(outer.id).tabs == pytest.approx([0.1])
    state.clear_tabs(outer.id)
    assert state.current_override(outer.id).tabs == []
    assert state.current_override(outer.id).tab_leads is False

    state.add_tab(outer.id, 0.9)
    state.add_tab(outer.id, 0.4)
    state.set_tab_leads(outer.id, True)
    state.set_tab_width(7.5)
    assert state.settings.tab_width == pytest.approx(7.5)
    presets, warnings, error = load_presets(presets_path)
    assert error is None and warnings == []
    assert presets.tab_width == pytest.approx(7.5)

    data, warnings, error = load_sidecar(str(path))
    assert error is None and warnings == []
    assert data.tab_width == pytest.approx(7.5)
    assert data.contours[outer.id].tabs == pytest.approx([0.4, 0.9])
    assert data.contours[outer.id].tab_leads is True

    state2 = DxfWorkspaceState(presets_path=presets_path)
    result = state2.load_file(
        str(path),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    assert result.model is not None
    assert state2.settings.tab_width == pytest.approx(7.5)
    override = state2.current_override(outer.id)
    assert override.tabs == pytest.approx([0.4, 0.9])
    assert override.tab_leads is True

    state2.batch_clear_tabs([outer.id])
    assert state2.current_override(outer.id).tabs == []
    assert state2.current_override(outer.id).tab_leads is False


def test_tab_toolpath_runs_gaps_leads_and_gcode(tmp_path):
    state, _ = _load_state(tmp_path)
    outer = next(
        c for c in state.model.contours
        if c.closed and c.role is Role.OUTER
    )
    hole = next(
        c for c in state.model.contours
        if c.closed and c.role is Role.HOLE
    )
    # Tabs are allowed on internal closed contours too.
    assert state.add_tab(hole.id, 0.5)
    hole_cut = next(
        c for c in state.toolpath.cuts if c.contour_id == hole.id
    )
    assert hole_cut.cut_style is CutStyle.TABS
    assert len(hole_cut.cut_runs) == 1
    assert len(hole_cut.cut_gaps) == 1

    state.set_tab_width(5.0)
    for fraction in (0.10, 0.40, 0.75):
        assert state.add_tab(outer.id, fraction)
    state.set_anchor(outer.id, 0.40)
    cut = next(c for c in state.toolpath.cuts if c.contour_id == outer.id)
    assert cut.cut_style is CutStyle.TABS
    assert cut.tabs == pytest.approx([0.10, 0.40, 0.75])
    assert cut.tab_width == pytest.approx(5.0)
    assert cut.tab_primary == 1
    total = segments_length(cut.segments)
    half = (5.0 / 2.0) / total
    assert cut.start_fraction == pytest.approx((0.40 + half) % 1.0)
    assert len(cut.cut_runs) == 3
    assert len(cut.cut_gaps) == 3
    assert cut.cut_runs[0]
    assert cut.cut_gaps[0]
    # Default: lead-in enabled at primary start only; lead-out disabled.
    assert cut.run_leads is not None and len(cut.run_leads) == 3
    assert cut.run_leads[0][0] is not None
    assert cut.run_leads[1][0] is None
    assert cut.run_leads[2][0] is None
    assert all(lead_out is None for _, lead_out in cut.run_leads)

    state.set_lead_settings(
        LeadSettings(
            lead_in_enabled=True,
            lead_in_type=LeadType.LINE_TANGENT,
            lead_in_length=4.0,
            lead_out_enabled=True,
            lead_out_type=LeadType.LINE_TANGENT,
            lead_out_length=4.0,
        )
    )
    # With tab leads off: normal lead-in at run 0 start, normal lead-out at
    # final run end; other tab-break edges have no leads.
    cut = next(c for c in state.toolpath.cuts if c.contour_id == outer.id)
    assert cut.run_leads[0][0] is not None
    assert cut.run_leads[0][1] is None
    assert cut.run_leads[1][0] is None
    assert cut.run_leads[1][1] is None
    assert cut.run_leads[2][0] is None
    assert cut.run_leads[2][1] is not None

    state.set_tab_leads(outer.id, True)
    cut = next(c for c in state.toolpath.cuts if c.contour_id == outer.id)
    for lead_in, lead_out in cut.run_leads:
        assert lead_in is not None and lead_in.segments
        assert lead_out is not None and lead_out.segments

    lines = state.generate_lines()
    text = "".join(lines)
    # 3 tab runs on outer + 1 tab run on hole + 1 normal open slit.
    assert text.count("M3 $0 S1") == 5
    assert text.count("M5 $0") == 5

    # Turning tab leads off leaves only the primary lead-in and lead-out.
    state.set_tab_leads(outer.id, False)
    cut = next(c for c in state.toolpath.cuts if c.contour_id == outer.id)
    assert cut.run_leads[0][0] is not None
    assert cut.run_leads[0][1] is None
    assert cut.run_leads[2][1] is not None


def test_tab_overlap_open_warning_and_invalid_width(tmp_path):
    state, _ = _load_state(tmp_path)
    outer = next(
        c for c in state.model.contours
        if c.closed and c.role is Role.OUTER
    )
    slit = next(c for c in state.model.contours if not c.closed)
    for fraction in (0.5, 0.5005):
        state.add_tab(outer.id, fraction)
    cut = next(c for c in state.toolpath.cuts if c.contour_id == outer.id)
    assert cut.tabs == pytest.approx([0.5])
    assert any(
        w.code == "tabs" and "Overlapping" in w.message
        for w in state.warnings
    )

    state.apply_overrides(
        {slit.id: ContourOverride(tabs=[0.5])}
    )
    slit_cut = next(c for c in state.toolpath.cuts if c.contour_id == slit.id)
    assert slit_cut.cut_style is CutStyle.NORMAL
    assert any(
        w.code == "tabs_open_contour" for w in state.warnings
    )

    state.clear_tabs(outer.id)
    state.set_tab_width(1000.0)
    state.add_tab(outer.id, 0.25)
    outer_cut = next(
        c for c in state.toolpath.cuts if c.contour_id == outer.id
    )
    assert outer_cut.cut_style is CutStyle.NORMAL
    assert any(
        w.code == "tabs" and "larger than the contour" in w.message
        for w in state.warnings
    )


def test_tabs_on_round_contour_accept_arbitrary_clock_positions():
    contour = Contour(
        id="disc",
        layer="CUT",
        segments=[Circle(Point(0, 0), 100.0)],
        closed=True,
        index=0,
        operation=Operation.CUT,
    )
    model = DxfModel(
        source_path="round.dxf",
        source_units="mm",
        machine_metric=True,
        layers=[LayerInfo("CUT", entity_count=1)],
        contours=[contour],
    )
    # 01:00, 04:00, 09:00 on a circle; arbitrary non-even spacing.
    override = ContourOverride(tabs=[0.08, 0.33, 0.75])
    toolpath = build_toolpath(
        model,
        ProcessSnapshot(metric=True, kerf=2.0),
        default_generation_settings(True),
        overrides={"disc": override},
    )
    cut = toolpath.cuts[0]
    assert cut.cut_style is CutStyle.TABS
    assert cut.tabs == pytest.approx([0.08, 0.33, 0.75])
    assert len(cut.cut_runs) == 3
    assert len(cut.cut_gaps) == 3
    assert all(run for run in cut.cut_runs)
    assert any(lead_in is not None for lead_in, _ in (cut.run_leads or []))
    assert not any(
        w.code in ("tabs", "tabs_open_contour") for w in toolpath.warnings
    )
