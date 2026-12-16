"""Zoomable, pannable view with a dot grid and drag-and-drop from the palette."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen, QWheelEvent
from PySide6.QtWidgets import QGraphicsView

from ..core.geometry import GRID
from .render import BACKGROUND, GRID_COLOR
from .scene import SchematicScene

SYMBOL_MIME = "application/x-schemcap-symbol"


class SchematicView(QGraphicsView):
    def __init__(self, scene: SchematicScene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setRubberBandSelectionMode(Qt.IntersectsItemShape)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setBackgroundBrush(BACKGROUND)
        self._pan_start: QPointF | None = None
        self.scale(2.0, 2.0)
        self.centerOn(0, 0)

    @property
    def zoom(self) -> float:
        return self.transform().m11()

    # -- grid -----------------------------------------------------------------------
    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawBackground(painter, rect)
        step = GRID
        while step * self.zoom < 8:
            step *= 5
        pen = QPen(GRID_COLOR, 0)
        pen.setCosmetic(True)
        pen.setWidthF(1.5 if step == GRID else 1.0)
        painter.setPen(pen)
        left = math.floor(rect.left() / step) * step
        top = math.floor(rect.top() / step) * step
        pts = []
        y = top
        while y <= rect.bottom():
            x = left
            while x <= rect.right():
                pts.append(QPointF(x, y))
                x += step
            y += step
        if len(pts) < 200_000:
            painter.drawPoints(pts)

    # -- zoom and pan ------------------------------------------------------------------
    def wheelEvent(self, event: QWheelEvent) -> None:
        factor = 1.0015 ** event.angleDelta().y()
        new_zoom = self.zoom * factor
        if 0.1 <= new_zoom <= 20:
            self.scale(factor, factor)
        event.accept()

    def zoom_by(self, factor: float) -> None:
        if 0.1 <= self.zoom * factor <= 20:
            self.scale(factor, factor)

    def fit_all(self) -> None:
        rect = QRectF()
        for it in self.scene().items():
            if it.isVisible():
                rect = rect.united(it.sceneBoundingRect())
        if rect.isNull() or rect.isEmpty():
            self.resetTransform()
            self.scale(2.0, 2.0)
            self.centerOn(0, 0)
            return
        self.fitInView(rect.adjusted(-40, -40, 40, 40), Qt.KeepAspectRatio)
        if self.zoom > 4:
            self.resetTransform()
            self.scale(4, 4)
            self.centerOn(rect.center())

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MiddleButton:
            self._pan_start = event.position()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._pan_start is not None:
            delta = event.position() - self._pan_start
            self._pan_start = event.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(delta.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(delta.y()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MiddleButton and self._pan_start is not None:
            self._pan_start = None
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # -- drag and drop from the palette ------------------------------------------------
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(SYMBOL_MIME):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(SYMBOL_MIME):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData().hasFormat(SYMBOL_MIME):
            sid = bytes(event.mimeData().data(SYMBOL_MIME)).decode()
            self.scene().place_at(sid, self.mapToScene(event.position().toPoint()))
            event.acceptProposedAction()
            self.setFocus()
        else:
            super().dropEvent(event)
