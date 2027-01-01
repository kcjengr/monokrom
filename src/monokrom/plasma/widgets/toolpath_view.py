"""QGraphicsView 2D renderer/editor for the DXF toolpath model."""
from __future__ import annotations

from math import degrees
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
)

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
from ..dxf.model import DxfModel, Role, Toolpath, ToolpathCut

NOMINAL_COLOR = QColor("#4b4b4b")
OUTER_COLOR = QColor("#f2f2f2")
HOLE_COLOR = QColor("#35c7ff")
OPEN_COLOR = QColor("#ffb347")
SELECTED_COLOR = QColor("#ff4d4d")
LEAD_IN_COLOR = QColor("#43d17a")
LEAD_OUT_COLOR = QColor("#e08cff")
PIERCE_COLOR = QColor("#ff3333")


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


class ToolpathView(QGraphicsView):
    contourSelected = Signal(str)
    anchorDragged = Signal(str, float)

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
        self._cut_items: dict[str, QGraphicsPathItem] = {}
        self._cut_map: dict[str, ToolpathCut] = {}
        self._start_markers: dict[str, QGraphicsEllipseItem] = {}
        self._drag_contour_id: Optional[str] = None
        self._drag_marker: Optional[QGraphicsEllipseItem] = None
        self._drag_fraction: Optional[float] = None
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
    ) -> None:
        self._model = model
        self._toolpath = toolpath
        self._selected_id = selected_id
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
        self._rebuild_scene()

    def select_contour(self, contour_id: Optional[str]) -> None:
        self._selected_id = contour_id
        for cid, item in self._cut_items.items():
            item.setPen(self._pen_for_contour(cid, selected=(cid == contour_id)))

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

    def _pen_for_contour(self, contour_id: str, selected: bool = False) -> QPen:
        cut = self._cut_map.get(contour_id)
        if selected:
            color = SELECTED_COLOR
            width = 3
        elif cut is None:
            color = OUTER_COLOR
            width = 2
        elif cut.role is Role.HOLE:
            color = HOLE_COLOR
            width = 2
        elif cut.role is Role.OPEN:
            color = OPEN_COLOR
            width = 2
        else:
            color = OUTER_COLOR
            width = 2
        pen = QPen(color)
        pen.setCosmetic(True)
        pen.setWidth(width)
        return pen

    def _rebuild_scene(self) -> None:
        scene = self.scene()
        scene.clear()
        self._cut_items.clear()
        self._cut_map.clear()
        self._start_markers.clear()
        self._drag_contour_id = None
        self._drag_marker = None
        self._drag_fraction = None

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
            for cut in self._toolpath.cuts:
                self._cut_map[cut.contour_id] = cut
                path = primitives_path(cut.segments)
                item = QGraphicsPathItem(path)
                item.setPen(self._pen_for_contour(cut.contour_id, cut.contour_id == self._selected_id))
                item.setData(0, ("cut", cut.contour_id))
                item.setZValue(2)
                scene.addItem(item)
                self._cut_items[cut.contour_id] = item
                bounds = path.boundingRect()
                extent = max(extent, bounds.width(), bounds.height())

                for lead, color in ((cut.lead_in, LEAD_IN_COLOR), (cut.lead_out, LEAD_OUT_COLOR)):
                    if lead is not None and lead.segments:
                        lead_path = primitives_path(lead.segments)
                        lead_item = QGraphicsPathItem(lead_path)
                        pen = QPen(color)
                        pen.setCosmetic(True)
                        pen.setWidth(2)
                        pen.setStyle(Qt.PenStyle.DashDotLine)
                        lead_item.setPen(pen)
                        lead_item.setZValue(3)
                        lead_item.setData(0, ("lead", cut.contour_id))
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
                            pierce.setData(0, ("pierce", cut.contour_id))
                            scene.addItem(pierce)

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
                marker.setData(0, ("marker", cut.contour_id))
                if cut.closed:
                    marker.setCursor(Qt.CursorShape.PointingHandCursor)
                scene.addItem(marker)
                self._start_markers[cut.contour_id] = marker

        rect = scene.itemsBoundingRect()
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
        self._selected_id = contour_id
        for cid, item in self._cut_items.items():
            item.setPen(self._pen_for_contour(cid, selected=(cid == contour_id)))

    def mousePressEvent(self, event) -> None:
        if event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton):
            self._panning = True
            self._pan_last = event.position().toPoint()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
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
