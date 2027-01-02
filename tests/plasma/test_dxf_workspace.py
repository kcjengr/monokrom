"""Tests for DXF workspace state, sidecar persistence, and presets."""
import os
from pathlib import Path

import ezdxf
import pytest

from monokrom.plasma.dxf.model import (
    ContourOverride,
    LeadSettings,
    LeadType,
    Operation,
    ProcessSnapshot,
    Role,
)
from monokrom.plasma.dxf.presets import Presets, load_presets, save_presets
from monokrom.plasma.dxf.project import (
    SidecarData,
    load_sidecar,
    save_sidecar,
    sidecar_path,
)
from monokrom.plasma.dxf.workspace import DxfWorkspaceState


def _dxf(tmp_path, name="part.dxf"):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    cut = {"layer": "CUT"}
    msp.add_line((0, 0), (100, 0), dxfattribs=cut)
    msp.add_line((100, 0), (100, 100), dxfattribs=cut)
    msp.add_line((100, 100), (0, 100), dxfattribs=cut)
    msp.add_line((0, 100), (0, 0), dxfattribs=cut)
    hole = {"layer": "CUT"}
    msp.add_line((20, 20), (80, 20), dxfattribs=hole)
    msp.add_line((80, 20), (80, 80), dxfattribs=hole)
    msp.add_line((80, 80), (20, 80), dxfattribs=hole)
    msp.add_line((20, 80), (20, 20), dxfattribs=hole)
    msp.add_line((0, 0), (10, 10), dxfattribs={"layer": "SLIT"})
    msp.add_text("note", dxfattribs={"layer": "NOTES"})
    path = tmp_path / name
    doc.saveas(path)
    return path


def _state(tmp_path, presets_path=None):
    state = DxfWorkspaceState(presets_path=presets_path or tmp_path / "presets.json")
    return state


def _load(state, path):
    result = state.load_file(
        str(path),
        metric=True,
        process=ProcessSnapshot(metric=True, kerf=2.0, thickness=3.0),
    )
    assert result.error is None
    assert result.model is not None
    return result


def test_load_file_layers_toolpath_and_generate(tmp_path):
    path = _dxf(tmp_path)
    state = _state(tmp_path)
    _load(state, path)
    assert state.model is not None
    assert state.layer_ops["CUT"] is Operation.CUT
    assert state.layer_ops["NOTES"] is Operation.IGNORE
    assert len(state.toolpath.cuts) == 3  # hole + outer + open slit
    ids = {c.contour_id for c in state.toolpath.cuts}
    assert len(ids) >= 2
    lines = state.generate_lines()
    assert "kcomp=1" in "".join(lines)
    assert "G21" in "".join(lines)


def test_sidecar_round_trip_anchor_and_overrides(tmp_path):
    path = _dxf(tmp_path)
    state = _state(tmp_path)
    _load(state, path)
    outer = next(
        c for c in state.model.contours
        if c.layer == "CUT" and c.closed and c.depth == 0
    )
    state.set_anchor(outer.id, 0.375)
    state.reverse_contour(outer.id)
    state.set_layer_operation("SLIT", Operation.IGNORE)
    state.set_lead_settings(
        LeadSettings(
            lead_in_enabled=True,
            lead_in_type=LeadType.ARC_CCW,
            lead_in_length=6.0,
            lead_in_radius=5.0,
            lead_out_enabled=True,
            lead_out_type=LeadType.LINE_TANGENT,
            lead_out_length=2.0,
        )
    )
    assert sidecar_path(str(path)).exists()
    data, warnings, error = load_sidecar(str(path))
    assert error is None and warnings == []
    assert data.layer_operations["SLIT"] == "ignore"
    assert data.contours[outer.id].anchor_fraction == pytest.approx(0.375)
    assert data.contours[outer.id].reversed is True
    assert data.lead_settings is not None
    assert data.lead_settings.lead_in_type is LeadType.ARC_CCW

    state2 = _state(tmp_path)
    result = _load(state2, path)
    assert result.model is not None
    assert state2.layer_ops["SLIT"] is Operation.IGNORE
    override = state2.current_override(outer.id)
    assert override.anchor_fraction == pytest.approx(0.375)
    assert override.reversed is True
    assert state2.settings.lead_settings.lead_in_type is LeadType.ARC_CCW
    assert state2.settings.lead_settings.lead_out_enabled is True


def test_sidecar_orphan_override_is_reported(tmp_path):
    path = _dxf(tmp_path)
    data = SidecarData(
        source=str(path),
        units="mm",
        contours={},
    )
    from monokrom.plasma.dxf.model import ContourOverride

    data.contours["missing-id"] = ContourOverride(ignored=True)
    assert save_sidecar(str(path), data) is None
    state = _state(tmp_path)
    result = _load(state, path)
    assert result.model is not None
    assert any("Orphaned" in message for message in state.sidecar_warnings)
    assert "missing-id" not in state.overrides


def test_undo_redo_restores_state_and_persists(tmp_path):
    path = _dxf(tmp_path)
    state = _state(tmp_path)
    _load(state, path)
    assert not state.undo_available()
    state.set_layer_operation("SLIT", Operation.IGNORE)
    assert state.undo_available()
    assert state.layer_ops["SLIT"] is Operation.IGNORE
    state.set_layer_operation("SLIT", Operation.CUT)
    assert len(state._undo_stack) == 2
    assert state.undo()
    assert state.layer_ops["SLIT"] is Operation.IGNORE
    assert state.redo()
    assert state.layer_ops["SLIT"] is Operation.CUT
    del state  # keep sidecar file readable for a new state
    state2 = _state(tmp_path)
    _load(state2, path)
    assert state2.layer_ops["SLIT"] is Operation.CUT


def test_global_presets_remember_layer_operations_and_lead_defaults(tmp_path):
    presets_path = tmp_path / "presets.json"
    path = _dxf(tmp_path)
    state = _state(tmp_path, presets_path)
    _load(state, path)
    state.set_layer_operation("SLIT", Operation.IGNORE)
    state.set_lead_settings(
        LeadSettings(
            lead_in_enabled=True,
            lead_in_type=LeadType.ARC_CW,
            lead_in_length=7.0,
        )
    )
    presets, warnings, error = load_presets(presets_path)
    assert error is None and warnings == []
    assert presets.layer_operations["SLIT"] == "ignore"
    assert presets.lead_settings.lead_in_type is LeadType.ARC_CW
    # New file with a layer of the same name picks up the preset.
    path2 = _dxf(tmp_path, "other.dxf")
    state2 = _state(tmp_path, presets_path)
    _load(state2, path2)
    assert state2.layer_ops["SLIT"] is Operation.IGNORE
    assert state2.settings.lead_settings.lead_in_type is LeadType.ARC_CW


def test_reset_all_leads_keeps_classification_overrides(tmp_path):
    path = _dxf(tmp_path)
    state = _state(tmp_path)
    _load(state, path)
    outer = next(
        c for c in state.model.contours
        if c.layer == "CUT" and c.closed and c.depth == 0
    )
    state.reverse_contour(outer.id)
    state.set_anchor(outer.id, 0.5)
    state.reset_all_leads()
    override = state.current_override(outer.id)
    assert override.reversed is True
    assert override.anchor_fraction is None
    assert override.lead_in is None and override.lead_out is None


def test_layer_order_reorder_undo_persists_and_changes_priority(tmp_path):
    path = _dxf(tmp_path)
    state = _state(tmp_path)
    _load(state, path)
    original = state.layer_names_in_order()
    assert "CUT" in original and "SLIT" in original
    reordered = ["SLIT"] + [name for name in original if name != "SLIT"]
    state.set_layer_order(reordered)
    assert state.layer_names_in_order() == reordered
    assert state.toolpath.cuts[0].layer == "SLIT"
    data, _, error = load_sidecar(str(path))
    assert error is None
    assert data.layer_order == reordered
    assert state.undo()
    assert state.layer_names_in_order() == original
    assert state.redo()
    assert state.layer_names_in_order() == reordered

    state2 = _state(tmp_path)
    _load(state2, path)
    assert state2.layer_names_in_order() == reordered
    assert state2.toolpath.cuts[0].layer == "SLIT"


def test_unwritable_sidecar_reports_error_without_failing_state(tmp_path):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root can write to read-only directories")
    directory = tmp_path / "ro"
    directory.mkdir()
    path = _dxf(directory)
    os.chmod(directory, 0o500)
    try:
        state = _state(tmp_path)
        _load(state, path)
        state.set_layer_operation("SLIT", Operation.IGNORE)
        assert state.sidecar_error is not None
        assert state.layer_ops["SLIT"] is Operation.IGNORE
        assert any("Could not save sidecar" in w for w in state.sidecar_warnings)
    finally:
        os.chmod(directory, 0o700)


def test_process_change_regenerates_offsets(tmp_path):
    path = _dxf(tmp_path)
    state = _state(tmp_path)
    _load(state, path)
    outer_before = next(
        c for c in state.toolpath.cuts
        if c.role is Role.OUTER
    )
    min_x_before = min(
        p.x for seg in outer_before.segments
        for p in (
            getattr(seg, "start", None),
            getattr(seg, "end", None),
        )
        if p is not None
    )
    changed = state.set_process(ProcessSnapshot(metric=True, kerf=6.0))
    assert changed is True
    outer_after = next(c for c in state.toolpath.cuts if c.role is Role.OUTER)
    min_x_after = min(
        p.x for seg in outer_after.segments
        for p in (
            getattr(seg, "start", None),
            getattr(seg, "end", None),
        )
        if p is not None
    )
    assert min_x_after < min_x_before


def test_project_serialization_tolerates_bad_data(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{not valid json", encoding="utf-8")
    data = SidecarData(
        layer_operations={"CUT": "cut"},
        lead_settings=LeadSettings(lead_in_length=3.0),
    )
    assert save_sidecar(str(tmp_path / "test.dxf"), data) is None
    loaded, warnings, error = load_sidecar(str(tmp_path / "test.dxf"))
    assert error is None
    assert loaded.layer_operations == {"CUT": "cut"}
    assert loaded.lead_settings.lead_in_length == 3.0
    loaded2, warnings2 = SidecarData.from_dict({"version": 99, "contours": "bad"})
    assert warnings2
    assert loaded2.contours == {}
    presets, pw, perr = load_presets(path)
    assert perr is not None  # corrupted JSON file
