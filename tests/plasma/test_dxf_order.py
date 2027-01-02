"""Cut-order and cross-layer nesting warning tests."""
from monokrom.plasma.dxf.geometry import Line, Point
from monokrom.plasma.dxf.model import (
    Contour,
    DxfModel,
    LayerInfo,
    Operation,
    ProcessSnapshot,
    Role,
)
from monokrom.plasma.dxf.pipeline import build_toolpath
from monokrom.plasma.dxf.settings import default_generation_settings


def _square(x0, y0, x1, y1):
    return [
        Line(Point(x0, y0), Point(x1, y0)),
        Line(Point(x1, y0), Point(x1, y1)),
        Line(Point(x1, y1), Point(x0, y1)),
        Line(Point(x0, y1), Point(x0, y0)),
    ]


def _model():
    outer = Contour(
        id="outer",
        layer="OUTER",
        segments=_square(0, 0, 100, 100),
        closed=True,
        index=0,
        operation=Operation.CUT,
    )
    hole = Contour(
        id="hole",
        layer="HOLES",
        segments=_square(20, 20, 80, 80),
        closed=True,
        index=1,
        operation=Operation.CUT,
    )
    return DxfModel(
        source_path="order.dxf",
        source_units="mm",
        machine_metric=True,
        layers=[
            LayerInfo("OUTER", entity_count=1),
            LayerInfo("HOLES", entity_count=1),
        ],
        contours=[outer, hole],
    )


def test_layer_order_is_primary_and_warns_on_cross_layer_nesting():
    model = _model()
    toolpath = build_toolpath(
        model,
        ProcessSnapshot(metric=True, kerf=2.0),
        default_generation_settings(True),
        layer_order=["OUTER", "HOLES"],
    )
    assert [cut.contour_id for cut in toolpath.cuts] == ["outer", "hole"]
    conflicts = [
        w for w in toolpath.warnings if w.code == "layer_order_containment"
    ]
    assert len(conflicts) == 1
    warning = conflicts[0]
    assert warning.layer == "OUTER"
    assert warning.contour_id == "outer"
    assert "OUTER" in warning.message and "HOLES" in warning.message
    assert "Move 'HOLES' above 'OUTER'" in warning.message

    # Putting the internal layer first clears the warning and changes order.
    model = _model()
    toolpath = build_toolpath(
        model,
        ProcessSnapshot(metric=True, kerf=2.0),
        default_generation_settings(True),
        layer_order=["HOLES", "OUTER"],
    )
    assert [cut.contour_id for cut in toolpath.cuts] == ["hole", "outer"]
    assert not [
        w for w in toolpath.warnings if w.code == "layer_order_containment"
    ]
