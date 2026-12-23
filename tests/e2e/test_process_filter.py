"""Cut process selection and cutchart pin refresh."""

import subprocess

import pytest

from .helpers import process_events, wait_ui

pytestmark = pytest.mark.e2e


def _current_cut(vcp):
    cuts = vcp.process_filter_service.get_filter_query()
    assert cuts, "no cut matches the current filters"
    return cuts[0]


def _valid_tools(vcp):
    plugin = vcp._plasma_plugin
    tools = []
    for number in range(1, 60):
        try:
            tools.append(plugin.tool_id(number)[0])
        except (IndexError, TypeError):
            continue
    return tools


def _select_cut(vcp, cut):
    """Point every filter dropdown at a known cut, like an operator would."""
    for key, widget_name in vcp.filter_fld_map.items():
        widget = getattr(vcp, widget_name)
        index = widget.findData(getattr(cut, vcp.relationship_fld_map[key]).id)
        assert index >= 0, "filter %s has no entry for cut %s" % (key, cut.id)
        widget.setCurrentIndex(index)
    process_events(0.1)


def test_filter_change_updates_parameters(vcp, machine_on):
    tools = _valid_tools(vcp)
    assert tools
    _select_cut(vcp, tools[0])

    thickness = vcp.filter_thickness
    original = thickness.currentIndex()
    for index in range(thickness.count()):
        if index == original:
            continue
        thickness.setCurrentIndex(index)
        if vcp.process_filter_service.get_filter_query():
            break
    else:
        pytest.skip("no alternate thickness matches a cut")

    cut = _current_cut(vcp)
    wait_ui(
        lambda: abs(vcp._material_thickness - cut.thickness.thickness) < 1e-6,
        timeout=5,
        message="material thickness did not follow the filter change",
    )
    assert vcp.lbl_process_name.text() == vcp.param_name.text()
    decimals = vcp.param_cutfeedrate.decimals()
    assert abs(vcp.param_cutfeedrate.value() - cut.cut_speed) < 10 ** -decimals


def test_cutchart_pin_refreshes_internal_state(vcp, machine_on):
    tools = _valid_tools(vcp)
    assert len(tools) > 1
    _select_cut(vcp, tools[0])

    target = next(tool for tool in tools if tool.id != tools[0].id)
    subprocess.run(
        ["halcmd", "setp", "qtpyvcp.cutchart-id", str(target.tool_number)],
        check=True,
    )

    wait_ui(
        lambda: vcp.filter_thickness.currentData() == target.thickness.id,
        timeout=5,
        message="filters did not follow the cutchart pin",
    )
    process_events(0.2)

    assert abs(vcp._material_thickness - target.thickness.thickness) < 1e-6
    assert vcp._tool_number == int(target.tool_number)
