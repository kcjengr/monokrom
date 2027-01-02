"""Tab placement data model, state, and persistence tests."""
import ezdxf
import pytest

from monokrom.plasma.dxf.model import ProcessSnapshot, Role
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
