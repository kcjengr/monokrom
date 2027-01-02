"""Unit tests for multi-contour selection and batch overrides."""
import ezdxf
import pytest

from monokrom.plasma.dxf.model import (
    ContourOverride,
    CutStyle,
    CutStyleOverride,
    LeadOverride,
    Operation,
    ProcessSnapshot,
    Role,
)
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
    msp.add_circle((30, 30), 5, dxfattribs={"layer": "CUT"})
    msp.add_circle((70, 30), 5, dxfattribs={"layer": "CUT"})
    path = tmp_path / "multi.dxf"
    doc.saveas(path)
    return path


def _state(tmp_path):
    path = _write_dxf(tmp_path)
    state = DxfWorkspaceState(presets_path=tmp_path / "presets.json")
    state.load_file(
        str(path),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0),
    )
    return state, path


def test_selection_set_toggle_and_reset(tmp_path):
    state, _ = _state(tmp_path)
    a, b, c = [contour.id for contour in state.model.contours]
    state.select_contour(a)
    assert state.selected_contour_id == a
    assert state.selected_contour_ids == [a]

    state.toggle_contour_selection(b)
    assert state.selected_contour_ids == [a, b]
    assert state.selected_contour_id == b

    state.toggle_contour_selection(a)
    assert state.selected_contour_ids == [b]
    assert state.selected_contour_id == b

    state.toggle_contour_selection(b)
    assert state.selected_contour_ids == []
    assert state.selected_contour_id is None

    state.select_contour(c)
    assert state.selected_contour_ids == [c]


def test_batch_ignore_reverse_flip_reset_single_undo(tmp_path):
    state, path = _state(tmp_path)
    contours = state.model.contours
    outer = next(c for c in contours if c.role is Role.OUTER)
    holes = [c for c in contours if c.role is Role.HOLE]
    ids = [outer.id, holes[0].id]

    state.batch_reverse(ids)
    assert state.current_override(outer.id).reversed is True
    assert state.current_override(holes[0].id).reversed is True
    assert state.current_override(holes[1].id).reversed is False
    state.undo()
    assert state.current_override(outer.id).reversed is False
    assert state.current_override(holes[0].id).reversed is False

    state.batch_flip_roles([outer.id, holes[0].id])
    assert state.current_override(outer.id).role is Role.HOLE
    assert state.current_override(holes[0].id).role is Role.OUTER
    state.undo()
    assert state.current_override(outer.id).role is None

    state.batch_set_ignored(ids, True)
    assert state.current_override(outer.id).ignored is True
    assert state.current_override(holes[0].id).ignored is True
    assert len(state.toolpath.cuts) == 1  # only the other hole remains
    sidecar, _, error = load_sidecar(str(path))
    assert error is None
    assert sidecar.contours[outer.id].ignored is True
    state.undo()
    assert state.current_override(outer.id).ignored is False
    assert len(state.toolpath.cuts) == 3

    state.batch_set_ignored(ids, True)
    state.batch_reset(ids)
    assert not state.overrides
    assert len(state.toolpath.cuts) == 3
    state.undo()
    assert state.current_override(outer.id).ignored is True


def test_batch_clear_override_section_single_undo_and_noop(tmp_path):
    state, _ = _state(tmp_path)
    contours = state.model.contours
    outer = next(c for c in contours if c.role is Role.OUTER)
    holes = [c for c in contours if c.role is Role.HOLE]
    state.apply_overrides(
        {
            outer.id: ContourOverride(
                lead_in=LeadOverride(length=5.0),
                cut_style=CutStyleOverride(style=CutStyle.PERFORATE),
            ),
            holes[0].id: ContourOverride(
                lead_in=LeadOverride(length=6.0),
                ignored=True,
            ),
            holes[1].id: ContourOverride(
                lead_out=LeadOverride(length=3.0),
            ),
        }
    )
    state.batch_clear_override_section(
        [outer.id, holes[0].id], "lead_in"
    )
    assert state.current_override(outer.id).lead_in is None
    assert (
        state.current_override(outer.id).cut_style.style
        is CutStyle.PERFORATE
    )
    assert state.current_override(holes[0].id).lead_in is None
    assert state.current_override(holes[0].id).ignored is True
    assert state.current_override(holes[1].id).lead_out.length == pytest.approx(3.0)

    # Repeating the clear is a no-op and does not add another undo entry.
    state.batch_clear_override_section(
        [outer.id, holes[0].id], "lead_in"
    )
    assert state.undo()
    assert state.current_override(outer.id).lead_in.length == pytest.approx(5.0)
    assert state.current_override(holes[0].id).lead_in.length == pytest.approx(6.0)
    assert state.redo()
    assert state.current_override(outer.id).lead_in is None
    assert state.current_override(holes[0].id).lead_in is None

    # Clearing cut style preserves other overrides and removes empty entries.
    state.batch_clear_override_section([outer.id, holes[0].id], "cut_style")
    assert state.current_override(outer.id).cut_style is None
    assert state.current_override(outer.id).lead_in is None
    assert state.current_override(holes[0].id).ignored is True
    assert state.undo()
    assert (
        state.current_override(outer.id).cut_style.style
        is CutStyle.PERFORATE
    )
