"""QGraphicsView 2D renderer/editor for the DXF toolpath model."""
from __future__ import annotations

from math import atan2, degrees
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsPolygonItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
)

from ..dxf.annotation import arrow_placements, arrow_size
from ..dxf.geometry import (
    Arc,
    Circle,
    Line,
    Point,
    distance,
    nearest_point_on_path,
    point_tangent_at_fraction,
    primitive_start,
)
from ..dxf.model import CutStyle, DxfModel, Role, Toolpath, ToolpathCut

NOMINAL_COLOR = QColor("#4b4b4b")
OUTER_COLOR = QColor("#f2f2f2")
HOLE_COLOR = QColor("#35c7ff")
OPEN_COLOR = QColor("#ffb347")
SELECTED_COLOR = QColor("#ff4d4d")
LEAD_IN_COLOR = QColor("#43d17a")
LEAD_OUT_COLOR = QColor("#e08cff")
PIERCE_COLOR = QColor("#ff3333")
ARROW_OUTLINE_COLOR = QColor("#141414")
KERF_BAND_ALPHA = 70
SELECTED_KERF_BAND_ALPHA = 130
ORIGIN_MARKER_COLOR = QColor("#ff4dd2")
GAP_COLOR = QColor("#707070")
TAB_COLOR = QColor("#ffd166")
TAB_GAP_COLOR = QColor("#b38f2e")


def _scene_point(p: Point) -> QPointF:
    return QPointF(p.x, -p.y)


def _model_point(p: QPointF) -> Point:
    return Point(p.x(), -p.y())


def primitives_path(segments) -> QPainterPath:
    path = QPainterPath()
    if not segments:
        return path
    path.moveTo(_scene_point(primitive_start(segments[0])))
    for segment in segments:
        if isinstance(segment, Line):
            path.lineTo(_scene_point(segment.end))
        elif isinstance(segment, Arc):
            rect = QRectF(
                segment.center.x - segment.radius,
                -segment.center.y - segment.radius,
                2.0 * segment.radius,
                2.0 * segment.radius,
            )
            path.arcTo(
                rect,
                degrees(segment.start_angle),
                degrees(segment.sweep),
            )
        elif isinstance(segment, Circle):
            rect = QRectF(
                segment.center.x - segment.radius,
                -segment.center.y - segment.radius,
                2.0 * segment.radius,
                2.0 * segment.radius,
            )
            path.addEllipse(rect)
    return path


def multi_primitives_path(run_lists) -> QPainterPath:
    path = QPainterPath()
    for segments in run_lists:
        part = primitives_path(segments)
        if not part.isEmpty():
            path.addPath(part)
    return path


class ToolpathView(QGraphicsView):
    contourSelected = Signal(str)
    contourToggled = Signal(str)
    anchorDragged = Signal(str, float)
    tabPlaced = Signal(str, float)
    tabMoved = Signal(str, int, float)
    tabRemoved = Signal(str, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.Antialiasing, True)
        self.setRenderHint(QPainter.TextAntialiasing, True)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QBrush(QColor("#141414")))
        self.setMouseTracking(True)
        self._toolpath: Optional[Toolpath] = None
        self._model: Optional[DxfModel] = None
        self._selected_id: Optional[str] = None
        self._selected_ids: set[str] = set()
        self._multi_select = False
        self._place_tabs = False
        self._kerf_width = 0.0
        self._cut_items: dict[str, QGraphicsPathItem] = {}
        self._cut_map: dict[str, ToolpathCut] = {}
        self._kerf_items: dict[str, QGraphicsPathItem] = {}
        self._arrow_items: dict[str, list[QGraphicsPolygonItem]] = {}
        self._gap_items: dict[str, list[QGraphicsPathItem]] = {}
        self._tab_bars: dict[tuple[str, int], QGraphicsPathItem] = {}
        self._tab_handles: dict[tuple[str, int], QGraphicsEllipseItem] = {}
        self._tab_centers: dict[tuple[str, int], Point] = {}
        self._tab_widths: dict[tuple[str, int], float] = {}
        self._origin_marker: Optional[Point] = None
        self._origin_marker_items: list[QGraphicsItem] = []
        self._start_markers: dict[str, QGraphicsEllipseItem] = {}
        self._drag_contour_id: Optional[str] = None
        self._drag_marker: Optional[QGraphicsEllipseItem] = None
        self._drag_fraction: Optional[float] = None
        self._drag_tab_contour_id: Optional[str] = None
        self._drag_tab_index: Optional[int] = None
        self._drag_tab_fraction: Optional[float] = None
        self._panning = False
        self._pan_last = None
        self._has_fitted = False
        self._pending_fit = False

    # -- Public API -----------------------------------------------------------

    def set_data(
        self,
        model: Optional[DxfModel],
        toolpath: Optional[Toolpath],
        selected_id: Optional[str] = None,
        fit: bool = False,
        kerf_width: float = 0.0,
        origin_marker: Optional[Point] = None,
        selected_ids: Optional[list[str]] = None,
    ) -> None:
        self._model = model
        self._toolpath = toolpath
        if selected_ids is not None:
            self._selected_ids = set(selected_ids)
            self._selected_id = selected_id or (
                selected_ids[-1] if selected_ids else None
            )
        else:
            self._selected_id = selected_id
            self._selected_ids = {selected_id} if selected_id else set()
        self._kerf_width = max(0.0, float(kerf_width))
        self._origin_marker = origin_marker
        self._rebuild_scene()
        if fit or not self._has_fitted:
            if self.isVisible() and self.viewport().width() > 10 and self.viewport().height() > 10:
                self.fit_contents()
                self._has_fitted = True
                self._pending_fit = False
            else:
                self._pending_fit = True

    def clear(self) -> None:
        self._model = None
        self._toolpath = None
        self._selected_id = None
        self._selected_ids = set()
        self._rebuild_scene()

    def set_multi_select(self, enabled: bool) -> None:
        self._multi_select = bool(enabled)

    def set_tab_placement(self, enabled: bool) -> None:
        self._place_tabs = bool(enabled)
        self.setCursor(
            Qt.CursorShape.CrossCursor
            if self._place_tabs
            else Qt.CursorShape.ArrowCursor
        )

    def select_contour(self, contour_id: Optional[str]) -> None:
        self._apply_selection_style(
            [contour_id] if contour_id is not None else [], contour_id
        )

    def select_contours(
        self, contour_ids, primary: Optional[str] = None
    ) -> None:
        self._apply_selection_style(list(contour_ids), primary)

    def fit_contents(self) -> None:
        rect = self.scene().itemsBoundingRect()
        if rect.isNull() or rect.width() <= 0 or rect.height() <= 0:
            return
        margin = max(rect.width(), rect.height()) * 0.05
        self.fitInView(
            rect.adjusted(-margin, -margin, margin, margin),
            Qt.AspectRatioMode.KeepAspectRatio,
        )

    def _apply_pending_fit(self) -> None:
        if self._pending_fit and self.isVisible():
            self._pending_fit = False
            self.fit_contents()
            self._has_fitted = True

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._pending_fit:
            QTimer.singleShot(0, self._apply_pending_fit)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._pending_fit and self.isVisible():
            self._apply_pending_fit()

    # -- Scene construction ---------------------------------------------------


    @staticmethod
    def _role_color(cut: Optional[ToolpathCut]) -> QColor:
        if cut is not None and cut.role is Role.HOLE:
            return QColor(HOLE_COLOR)
        if cut is not None and cut.role is Role.OPEN:
            return QColor(OPEN_COLOR)
        return QColor(OUTER_COLOR)

    def _pen_for_contour(self, contour_id: str, selected: bool = False) -> QPen:
        cut = self._cut_map.get(contour_id)
        color = QColor(SELECTED_COLOR) if selected else self._role_color(cut)
        pen = QPen(color)
        pen.setCosmetic(True)
        pen.setWidth(3 if selected else 2)
        return pen

    def _band_pen(self, contour_id: str, selected: bool = False) -> QPen:
        cut = self._cut_map.get(contour_id)
        color = QColor(SELECTED_COLOR) if selected else self._role_color(cut)
        color.setAlpha(SELECTED_KERF_BAND_ALPHA if selected else KERF_BAND_ALPHA)
        pen = QPen(color)
        pen.setCosmetic(False)
        pen.setWidthF(max(self._kerf_width, 1e-6))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return pen

    def _apply_selection_style(
        self, contour_ids, primary: Optional[str] = None
    ) -> None:
        self._selected_ids = set(contour_ids)
        self._selected_id = primary or (
            list(self._selected_ids)[-1] if self._selected_ids else None
        )
        for cid, item in self._cut_items.items():
            selected = cid in self._selected_ids
            item.setPen(self._pen_for_contour(cid, selected=selected))
            band = self._kerf_items.get(cid)
            if band is not None:
                band.setPen(self._band_pen(cid, selected=selected))
            cut = self._cut_map.get(cid)
            color = QColor(SELECTED_COLOR) if selected else self._role_color(cut)
            for arrow in self._arrow_items.get(cid, []):
                arrow.setBrush(QBrush(color))

    def _make_arrow_item(
        self,
        point: Point,
        tangent: Point,
        length: float,
        color: QColor,
    ) -> QGraphicsPolygonItem:
        half_width = length * 0.3
        tip = length * 0.55
        back = -length * 0.45
        polygon = QPolygonF(
            [
                QPointF(tip, 0.0),
                QPointF(back, half_width),
                QPointF(back, -half_width),
            ]
        )
        item = QGraphicsPolygonItem(polygon)
        item.setPos(_scene_point(point))
        item.setRotation(degrees(atan2(-tangent.y, tangent.x)))
        item.setBrush(QBrush(color))
        outline = QPen(ARROW_OUTLINE_COLOR)
        outline.setCosmetic(True)
        outline.setWidth(1)
        item.setPen(outline)
        item.setZValue(3.5)
        return item

    def _make_origin_marker_items(self, point: Point) -> list[QGraphicsItem]:
        path = QPainterPath()
        path.addEllipse(QRectF(-7.0, -7.0, 14.0, 14.0))
        path.moveTo(-13.0, 0.0)
        path.lineTo(13.0, 0.0)
        path.moveTo(0.0, -13.0)
        path.lineTo(0.0, 13.0)
        # Positive X points right and positive Y points up in scene coords.
        path.moveTo(7.0, 0.0)
        path.lineTo(19.0, 0.0)
        path.moveTo(15.0, -3.0)
        path.lineTo(19.0, 0.0)
        path.lineTo(15.0, 3.0)
        path.moveTo(0.0, -7.0)
        path.lineTo(0.0, -19.0)
        path.moveTo(-3.0, -15.0)
        path.lineTo(0.0, -19.0)
        path.lineTo(3.0, -15.0)
        marker = QGraphicsPathItem(path)
        marker.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        marker.setPen(QPen(ORIGIN_MARKER_COLOR, 2))
        marker.setPos(_scene_point(point))
        marker.setZValue(9)
        label = QGraphicsSimpleTextItem("ORIGIN")
        label.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        label.setBrush(QBrush(ORIGIN_MARKER_COLOR))
        label.setPos(_scene_point(point))
        label.setTransform(label.transform().translate(16.0, 4.0))
        label.setZValue(9)
        return [marker, label]

    def _rebuild_scene(self) -> None:
        scene = self.scene()
        scene.clear()
        self._cut_items.clear()
        self._cut_map.clear()
        self._kerf_items.clear()
        self._arrow_items.clear()
        self._gap_items.clear()
        self._tab_bars.clear()
        self._tab_handles.clear()
        self._tab_centers.clear()
        self._tab_widths.clear()
        self._origin_marker_items.clear()
        self._start_markers.clear()
        self._drag_contour_id = None
        self._drag_marker = None
        self._drag_fraction = None
        self._drag_tab_contour_id = None
        self._drag_tab_index = None
        self._drag_tab_fraction = None

        if self._model is not None:
            # Nominal source geometry as a dim dashed ghost.
            nominal_pen = QPen(NOMINAL_COLOR)
            nominal_pen.setCosmetic(True)
            nominal_pen.setWidth(1)
            nominal_pen.setStyle(Qt.PenStyle.DashLine)
            for contour in self._model.contours:
                path = primitives_path(contour.segments)
                if path.elementCount() == 0 and path.isEmpty():
                    continue
                item = QGraphicsPathItem(path)
                item.setPen(nominal_pen)
                item.setData(0, ("nominal", contour.id))
                item.setZValue(0)
                scene.addItem(item)

        extent = 1.0
        if self._toolpath is not None:
            cut_paths = {
                cut.contour_id: (
                    multi_primitives_path(cut.cut_runs)
                    if cut.cut_runs
                    else primitives_path(cut.segments)
                )
                for cut in self._toolpath.cuts
            }
            for path in cut_paths.values():
                bounds = path.boundingRect()
                extent = max(extent, bounds.width(), bounds.height())
            for cut in self._toolpath.cuts:
                self._cut_map[cut.contour_id] = cut
            arrow_length = arrow_size(self._kerf_width, extent)
            arrow_spacing = max(
                extent * 0.22, max(self._kerf_width, 0.0) * 12.0, 1e-6
            )

            for cut in self._toolpath.cuts:
                contour_id = cut.contour_id
                selected = contour_id in self._selected_ids
                path = cut_paths[contour_id]
                if cut.cut_gaps:
                    gap_pen = QPen(
                        TAB_GAP_COLOR
                        if cut.cut_style is CutStyle.TABS
                        else GAP_COLOR
                    )
                    gap_pen.setCosmetic(True)
                    gap_pen.setWidth(
                        2 if cut.cut_style is CutStyle.TABS else 1
                    )
                    gap_pen.setStyle(Qt.PenStyle.DashLine)
                    gaps: list[QGraphicsPathItem] = []
                    for gap in cut.cut_gaps:
                        gap_path = primitives_path(gap)
                        if gap_path.isEmpty():
                            continue
                        gap_item = QGraphicsPathItem(gap_path)
                        gap_item.setPen(gap_pen)
                        gap_item.setZValue(0.5)
                        scene.addItem(gap_item)
                        gaps.append(gap_item)
                    self._gap_items[contour_id] = gaps
                if self._kerf_width > 0.0:
                    band = QGraphicsPathItem(path)
                    band.setPen(self._band_pen(contour_id, selected=selected))
                    band.setZValue(1)
                    scene.addItem(band)
                    self._kerf_items[contour_id] = band
                item = QGraphicsPathItem(path)
                item.setPen(self._pen_for_contour(contour_id, selected=selected))
                item.setData(0, ("cut", contour_id))
                item.setZValue(2)
                scene.addItem(item)
                self._cut_items[contour_id] = item

                arrow_color = (
                    QColor(SELECTED_COLOR) if selected else self._role_color(cut)
                )
                arrows: list[QGraphicsPolygonItem] = []
                for point, tangent in arrow_placements(cut, arrow_spacing):
                    arrow = self._make_arrow_item(
                        point, tangent, arrow_length, arrow_color
                    )
                    scene.addItem(arrow)
                    arrows.append(arrow)
                self._arrow_items[contour_id] = arrows

                leads_to_draw: list[tuple[object, QColor]] = []
                if cut.run_leads:
                    for lead_in, lead_out in cut.run_leads:
                        if lead_in is not None:
                            leads_to_draw.append(
                                (lead_in, LEAD_IN_COLOR)
                            )
                        if lead_out is not None:
                            leads_to_draw.append(
                                (lead_out, LEAD_OUT_COLOR)
                            )
                else:
                    leads_to_draw = [
                        (cut.lead_in, LEAD_IN_COLOR),
                        (cut.lead_out, LEAD_OUT_COLOR),
                    ]
                for lead, color in leads_to_draw:
                    if lead is not None and lead.segments:
                        lead_path = primitives_path(lead.segments)
                        lead_item = QGraphicsPathItem(lead_path)
                        pen = QPen(color)
                        pen.setCosmetic(True)
                        pen.setWidth(2)
                        pen.setStyle(Qt.PenStyle.DashDotLine)
                        lead_item.setPen(pen)
                        lead_item.setZValue(3)
                        lead_item.setData(0, ("lead", contour_id))
                        scene.addItem(lead_item)
                        if lead.pierce_point is not None:
                            pierce = QGraphicsEllipseItem(-2, -2, 4, 4)
                            pierce.setPos(
                                _scene_point(
                                    Point(lead.pierce_point[0], lead.pierce_point[1])
                                )
                            )
                            pierce.setPen(QPen(PIERCE_COLOR))
                            pierce.setBrush(QBrush(PIERCE_COLOR))
                            pierce.setZValue(4)
                            pierce.setData(0, ("pierce", contour_id))
                            scene.addItem(pierce)

                if cut.tabs:
                    tab_width = cut.tab_width if cut.tab_width > 0 else max(
                        extent * 0.04, 1e-6
                    )
                    handle_radius = max(extent * 0.008, 1.5)
                    for tab_index, fraction in enumerate(cut.tabs):
                        point, tangent = point_tangent_at_fraction(
                            cut.segments, fraction
                        )
                        bar_start = point - tangent * (tab_width / 2.0)
                        bar_end = point + tangent * (tab_width / 2.0)
                        bar_path = QPainterPath(_scene_point(bar_start))
                        bar_path.lineTo(_scene_point(bar_end))
                        bar = QGraphicsPathItem(bar_path)
                        bar_pen = QPen(TAB_COLOR)
                        bar_pen.setCosmetic(True)
                        bar_pen.setWidth(6)
                        bar_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                        bar.setPen(bar_pen)
                        bar.setZValue(12)
                        scene.addItem(bar)
                        handle = QGraphicsEllipseItem(
                            -handle_radius,
                            -handle_radius,
                            2.0 * handle_radius,
                            2.0 * handle_radius,
                        )
                        handle.setPos(_scene_point(point))
                        handle.setBrush(QBrush(TAB_COLOR))
                        handle.setPen(QPen(QColor("#3a2c00"), 1))
                        handle.setZValue(13)
                        handle.setCursor(
                            Qt.CursorShape.PointingHandCursor
                        )
                        scene.addItem(handle)
                        key = (contour_id, tab_index)
                        self._tab_bars[key] = bar
                        self._tab_handles[key] = handle
                        self._tab_centers[key] = point
                        self._tab_widths[key] = tab_width

                # Cut order label at the start point.
                start_point, _ = (
                    point_tangent_at_fraction(cut.segments, cut.start_fraction)
                    if cut.closed
                    else (primitive_start(cut.segments[0]), None)
                )
                label = QGraphicsSimpleTextItem(str(cut.order_index + 1))
                label.setBrush(QBrush(QColor("#8fa8ff")))
                label.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
                label.setPos(_scene_point(start_point))
                label.setZValue(8)
                scene.addItem(label)

                # Start point marker; draggable for closed contours.
                marker_radius = max(0.5, extent * 0.004)
                marker = QGraphicsEllipseItem(
                    -marker_radius, -marker_radius,
                    2.0 * marker_radius, 2.0 * marker_radius,
                )
                marker.setPos(_scene_point(start_point))
                marker.setBrush(QBrush(QColor("#ffe66d")))
                marker.setPen(QPen(QColor("#222222")))
                marker.setZValue(10)
                marker.setData(0, ("marker", contour_id))
                if cut.closed:
                    marker.setCursor(Qt.CursorShape.PointingHandCursor)
                scene.addItem(marker)
                self._start_markers[contour_id] = marker

        if self._origin_marker is not None:
            self._origin_marker_items = self._make_origin_marker_items(
                self._origin_marker
            )
            for item in self._origin_marker_items:
                scene.addItem(item)

        rect = scene.itemsBoundingRect()
        if self._origin_marker is not None:
            marker_pos = _scene_point(self._origin_marker)
            pad = max(extent * 0.04, 1.0)
            marker_rect = QRectF(
                marker_pos.x() - pad,
                marker_pos.y() - pad,
                2.0 * pad,
                2.0 * pad,
            )
            rect = marker_rect if rect.isNull() else rect.united(marker_rect)
        if not rect.isNull():
            pad = max(rect.width(), rect.height()) * 0.25
            scene.setSceneRect(rect.adjusted(-pad, -pad, pad, pad))

    # -- Interaction ----------------------------------------------------------

    def _view_scale(self) -> float:
        scale = abs(self.transform().m11())
        return scale if scale > 1e-9 else 1.0

    def _pick_marker(self, pos) -> Optional[str]:
        best_id: Optional[str] = None
        best_distance = 12.0
        for contour_id, marker in self._start_markers.items():
            cut = self._cut_map.get(contour_id)
            if cut is None or not cut.closed:
                continue
            marker_pos = self.mapFromScene(marker.scenePos())
            dist = (
                (marker_pos.x() - pos.x()) ** 2
                + (marker_pos.y() - pos.y()) ** 2
            ) ** 0.5
            if dist <= best_distance:
                best_distance = dist
                best_id = contour_id
        return best_id

    def _pick_tab(self, pos) -> Optional[tuple[str, int]]:
        best_key: Optional[tuple[str, int]] = None
        best_distance = 14.0
        for key, point in self._tab_centers.items():
            marker_pos = self.mapFromScene(_scene_point(point))
            dist = (
                (marker_pos.x() - pos.x()) ** 2
                + (marker_pos.y() - pos.y()) ** 2
            ) ** 0.5
            if dist <= best_distance:
                best_distance = dist
                best_key = key
        return best_key

    def _update_tab_glyph(
        self, contour_id: str, tab_index: int, fraction: float
    ) -> None:
        key = (contour_id, tab_index)
        cut = self._cut_map.get(contour_id)
        bar = self._tab_bars.get(key)
        handle = self._tab_handles.get(key)
        if cut is None or bar is None or handle is None:
            return
        point, tangent = point_tangent_at_fraction(
            cut.segments, fraction
        )
        width = self._tab_widths.get(key, cut.tab_width)
        bar_start = point - tangent * (width / 2.0)
        bar_end = point + tangent * (width / 2.0)
        bar_path = QPainterPath(_scene_point(bar_start))
        bar_path.lineTo(_scene_point(bar_end))
        bar.setPath(bar_path)
        handle.setPos(_scene_point(point))
        self._tab_centers[key] = point

    def _pick_contour(self, pos) -> Optional[str]:
        scene_pos = self.mapToScene(pos)
        model_pos = _model_point(scene_pos)
        tolerance = 8.0 / self._view_scale()
        best_id: Optional[str] = None
        best_distance = tolerance
        for contour_id, cut in self._cut_map.items():
            _, nearest = nearest_point_on_path(cut.segments, model_pos)
            dist = distance(nearest, model_pos)
            for lead in (cut.lead_in, cut.lead_out):
                if lead is not None and lead.segments:
                    _, lead_nearest = nearest_point_on_path(lead.segments, model_pos)
                    dist = min(dist, distance(lead_nearest, model_pos))
            if dist <= best_distance:
                best_distance = dist
                best_id = contour_id
        return best_id

    def _select_contour_item(self, contour_id: str) -> None:
        self._apply_selection_style([contour_id], contour_id)

    def _clear_selection(self) -> None:
        self._apply_selection_style([], None)
        self.contourSelected.emit("")

    def mousePressEvent(self, event) -> None:
        if event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton):
            self._panning = True
            self._pan_last = event.position().toPoint()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if self._place_tabs:
                tab_key = self._pick_tab(pos)
                if tab_key is not None:
                    self.tabRemoved.emit(tab_key[0], tab_key[1])
                    event.accept()
                    return
                contour_id = self._pick_contour(pos)
                if contour_id is not None:
                    cut = self._cut_map.get(contour_id)
                    if cut is not None:
                        model_pos = _model_point(self.mapToScene(pos))
                        fraction, _ = nearest_point_on_path(
                            cut.segments, model_pos
                        )
                        self.tabPlaced.emit(contour_id, fraction)
                    event.accept()
                    return
                self._clear_selection()
                event.accept()
                return
            if self._multi_select:
                contour_id = self._pick_marker(pos)
                if contour_id is None:
                    contour_id = self._pick_contour(pos)
                if contour_id is not None:
                    self.contourToggled.emit(contour_id)
                    event.accept()
                    return
                self._clear_selection()
                event.accept()
                return
            tab_key = self._pick_tab(pos)
            if tab_key is not None:
                contour_id, tab_index = tab_key
                cut = self._cut_map.get(contour_id)
                if cut is not None and 0 <= tab_index < len(cut.tabs):
                    self._drag_tab_contour_id = contour_id
                    self._drag_tab_index = tab_index
                    self._drag_tab_fraction = cut.tabs[tab_index]
                    self._select_contour_item(contour_id)
                    self.contourSelected.emit(contour_id)
                    event.accept()
                    return
            marker_id = self._pick_marker(pos)
            if marker_id is not None:
                cut = self._cut_map[marker_id]
                self._drag_contour_id = marker_id
                self._drag_marker = self._start_markers[marker_id]
                self._drag_fraction = cut.start_fraction
                self._select_contour_item(marker_id)
                self.contourSelected.emit(marker_id)
                event.accept()
                return
            contour_id = self._pick_contour(pos)
            if contour_id is not None:
                self._select_contour_item(contour_id)
                self.contourSelected.emit(contour_id)
                event.accept()
                return
            self._clear_selection()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._panning and self._pan_last is not None:
            current = event.position().toPoint()
            delta = current - self._pan_last
            self._pan_last = current
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - delta.x()
            )
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - delta.y()
            )
            event.accept()
            return
        if self._drag_tab_contour_id is not None:
            cut = self._cut_map.get(self._drag_tab_contour_id)
            if (
                cut is not None
                and self._drag_tab_index is not None
            ):
                scene_pos = self.mapToScene(event.position().toPoint())
                model_pos = _model_point(scene_pos)
                fraction, _ = nearest_point_on_path(cut.segments, model_pos)
                self._drag_tab_fraction = fraction
                self._update_tab_glyph(
                    self._drag_tab_contour_id,
                    self._drag_tab_index,
                    fraction,
                )
                event.accept()
                return
        if self._drag_contour_id is not None and self._drag_marker is not None:
            cut = self._cut_map.get(self._drag_contour_id)
            if cut is not None:
                scene_pos = self.mapToScene(event.position().toPoint())
                model_pos = _model_point(scene_pos)
                fraction, nearest = nearest_point_on_path(cut.segments, model_pos)
                self._drag_fraction = fraction
                self._drag_marker.setPos(_scene_point(nearest))
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._panning and event.button() in (
            Qt.MouseButton.MiddleButton,
            Qt.MouseButton.RightButton,
        ):
            self._panning = False
            self._pan_last = None
            event.accept()
            return
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._drag_tab_contour_id is not None
        ):
            contour_id = self._drag_tab_contour_id
            tab_index = self._drag_tab_index
            fraction = self._drag_tab_fraction
            self._drag_tab_contour_id = None
            self._drag_tab_index = None
            self._drag_tab_fraction = None
            if (
                contour_id is not None
                and tab_index is not None
                and fraction is not None
            ):
                self.tabMoved.emit(contour_id, tab_index, fraction)
            event.accept()
            return
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._drag_contour_id is not None
        ):
            contour_id = self._drag_contour_id
            fraction = self._drag_fraction
            self._drag_contour_id = None
            self._drag_marker = None
            self._drag_fraction = None
            if fraction is not None:
                self.anchorDragged.emit(contour_id, fraction)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        factor = 1.15 if event.angleDelta().y() > 0 else 1.0 / 1.15
        self.scale(factor, factor)
        event.accept()
