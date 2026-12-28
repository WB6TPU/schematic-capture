"""Graphical symbol editor: draw a symbol, place pins, set its properties and SPICE line.

Works on a plain dict in the symbol file format (see docs/symbol-format.md) and
saves it as one JSON file in the user's symbol folder.
"""

from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QBrush,
    QColor,
    QGuiApplication,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from ..core import dxf
from ..core import symbol_edit as se
from ..core.geometry import GRID
from .dxf_import import DxfImportDialog
from .render import (
    BACKGROUND,
    GRID_COLOR,
    LINE_WIDTH,
    SELECT_COLOR,
    SYMBOL_COLOR,
    draw_symbol,
    draw_text,
    graphics_path,
)

SELECT, LINE, POLY, RECT, CIRCLE, ARC, TEXT, PIN = "select", "line", "poly", "rect", "circle", "arc", "text", "pin"
TOOL_NAMES = {SELECT: "Select", LINE: "Line", POLY: "Polygon", RECT: "Rectangle", CIRCLE: "Circle",
              ARC: "Arc", TEXT: "Text", PIN: "Pin"}
TOOL_KEYS = {SELECT: "S", LINE: "L", POLY: "G", RECT: "R", CIRCLE: "C", ARC: "A", TEXT: "T", PIN: "P"}
TOOL_HINTS = {
    SELECT: "Click to select (Shift adds), drag to move, drag a square handle to reshape, drag on empty "
            "space to box-select. Double-click text or a pin to edit it. Del deletes.",
    LINE: "Click to add points; double-click, Enter or right-click to finish. Esc cancels.",
    POLY: "Click to add corners; double-click, Enter or right-click to close the shape. Esc cancels.",
    RECT: "Drag from one corner to the other.",
    CIRCLE: "Press at the centre and drag out the radius.",
    ARC: "Click the centre, then the start point, then the end point (counter-clockwise).",
    TEXT: "Click where the text goes.",
    PIN: "Click on a grid point to add a pin (pins always sit on the 10-unit grid).",
}
PIN_COLOR = QColor("#d0302f")
HANDLE = 3.0      # handle half-size, scene units
PICK = 4.0        # pick tolerance, scene units


def _graphic_path(g: dict[str, Any]) -> QPainterPath:
    return graphics_path(SimpleNamespace(graphics=[g]))


def _text_rect(g: dict[str, Any]) -> QRectF:
    x0, y0, x1, y1 = se.bounds(g)
    return QRectF(x0, y0, x1 - x0, y1 - y0)


class SymbolCanvas(QGraphicsView):
    """The drawing area. All painting happens in drawForeground from the editor's data."""

    changed = Signal(str)          # an edit was made; argument describes it (for undo)
    selectionChanged = Signal()
    status = Signal(str)

    def __init__(self, editor: SymbolEditor):
        super().__init__()
        self.editor = editor
        self.setScene(QGraphicsScene(-400, -300, 800, 600, self))
        self.setRenderHint(QPainter.Antialiasing)
        self.setMouseTracking(True)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setBackgroundBrush(BACKGROUND)
        self.scale(4, 4)
        self.centerOn(0, 0)
        self.tool = SELECT
        self.snap_step = 5.0
        self.fill = False
        self.selection: set[tuple[str, int]] = set()
        self._pts: list[tuple[float, float]] = []   # points of the shape being drawn
        self._cursor = (0.0, 0.0)
        self._drag: dict[str, Any] | None = None
        self._pan: QPointF | None = None

    # -- helpers ------------------------------------------------------------------------
    @property
    def data(self) -> dict[str, Any]:
        return self.editor.data

    def scene_xy(self, event) -> tuple[float, float]:
        p = self.mapToScene(event.position().toPoint())
        return p.x(), p.y()

    def snapped(self, x: float, y: float, step: float | None = None) -> tuple[float, float]:
        step = step or self.snap_step
        return se.snap(x, step), se.snap(y, step)

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        self._pts = []
        self._drag = None
        self.viewport().setCursor(Qt.ArrowCursor if tool == SELECT else Qt.CrossCursor)
        self.status.emit(TOOL_HINTS[tool])
        self.viewport().update()

    def hit(self, x: float, y: float) -> tuple[str, int] | None:
        for i, p in reversed(list(enumerate(self.data.get("pins", [])))):
            if math.hypot(p["at"][0] - x, p["at"][1] - y) <= PICK:
                return ("p", i)
        stroker = QPainterPathStroker()
        stroker.setWidth(PICK * 2)
        pt = QPointF(x, y)
        for i, g in reversed(list(enumerate(self.data.get("graphics", [])))):
            if g["type"] == "text":
                if _text_rect(g).adjusted(-2, -2, 2, 2).contains(pt):
                    return ("g", i)
                continue
            path = _graphic_path(g)
            if stroker.createStroke(path).contains(pt) or (g.get("fill") and path.contains(pt)):
                return ("g", i)
        return None

    def handle_hit(self, x: float, y: float) -> tuple[int, int] | None:
        graphics = [i for kind, i in self.selection if kind == "g"]
        if len(graphics) != 1 or len(self.selection) != 1:
            return None
        g = self.data["graphics"][graphics[0]]
        for k, (hx, hy) in enumerate(se.handles(g)):
            if abs(hx - x) <= HANDLE + 1 and abs(hy - y) <= HANDLE + 1:
                return graphics[0], k
        return None

    # -- painting -------------------------------------------------------------------------
    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        painter.fillRect(rect, BACKGROUND)
        step = self.snap_step if self.transform().m11() * self.snap_step >= 6 else GRID
        pen = QPen(GRID_COLOR, 0)
        x = math.floor(rect.left() / step) * step
        minor = []
        while x <= rect.right():
            y = math.floor(rect.top() / step) * step
            while y <= rect.bottom():
                minor.append(QPointF(x, y))
                y += step
            x += step
        pen.setCosmetic(True)
        pen.setWidthF(2.0 if step == GRID else 1.0)
        painter.setPen(pen)
        painter.drawPoints(minor)
        if step != GRID:
            major_pen = QPen(GRID_COLOR.darker(115), 2.0)
            major_pen.setCosmetic(True)
            painter.setPen(major_pen)
            x = math.floor(rect.left() / GRID) * GRID
            major = []
            while x <= rect.right():
                y = math.floor(rect.top() / GRID) * GRID
                while y <= rect.bottom():
                    major.append(QPointF(x, y))
                    y += GRID
                x += GRID
            painter.drawPoints(major)
        origin = QPen(QColor("#8a8a80"), 0)
        painter.setPen(origin)
        painter.drawLine(QPointF(-6, 0), QPointF(6, 0))
        painter.drawLine(QPointF(0, -6), QPointF(0, 6))

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        painter.setRenderHint(QPainter.Antialiasing)
        data = self.data
        sel_g = {i for k, i in self.selection if k == "g"}
        sel_p = {i for k, i in self.selection if k == "p"}
        offset = self._drag["offset"] if self._drag and self._drag["kind"] == "move" else (0, 0)
        for i, g in enumerate(data.get("graphics", [])):
            if i in sel_g and offset != (0, 0):
                g = copy.deepcopy(g)
                se.translate(g, *offset)
            draw_symbol(painter, SimpleNamespace(graphics=[g]), color=SELECT_COLOR if i in sel_g else SYMBOL_COLOR,
                        width=LINE_WIDTH)
        for i, p in enumerate(data.get("pins", [])):
            x, y = p["at"]
            if i in sel_p:
                x, y = x + offset[0], y + offset[1]
            color = SELECT_COLOR if i in sel_p else PIN_COLOR
            painter.setPen(QPen(color, 0.8))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(x, y), 2.2, 2.2)
            label = str(p["number"]) if str(p.get("name", "")) == str(p["number"]) else f"{p['number']} {p['name']}"
            font = painter.font()
            font.setPixelSize(4)
            draw_text(painter, x + 3, y - 3.5, label, "l", color, font)
        # where the reference designator and values will go
        side = se.label_side(data)
        x0, y0, x1, y1 = self.editor.extent()
        lx, ly, anchor = {"right": (x1 + 4, (y0 + y1) / 2, "l"), "left": (x0 - 4, (y0 + y1) / 2, "r"),
                          "above": ((x0 + x1) / 2, y0 - 5, "c"), "below": ((x0 + x1) / 2, y1 + 5, "c")}[side]
        font = painter.font()
        font.setPixelSize(6)
        draw_text(painter, lx, ly, f"{data.get('refPrefix', 'X')}?", anchor, QColor("#9aa3ad"), font)
        # handles of a single selected graphic
        if len(self.selection) == 1 and sel_g and offset == (0, 0):
            g = data["graphics"][next(iter(sel_g))]
            painter.setPen(QPen(SELECT_COLOR, 0.6))
            painter.setBrush(QBrush(QColor("white")))
            for hx, hy in se.handles(g):
                painter.drawRect(QRectF(hx - HANDLE / 2, hy - HANDLE / 2, HANDLE, HANDLE))
        # shape being drawn
        preview = self.preview_graphic()
        if preview:
            draw_symbol(painter, SimpleNamespace(graphics=[preview]), color=QColor("#3a7bd5"), width=LINE_WIDTH)
        if self._drag and self._drag["kind"] == "box":
            x0, y0 = self._drag["start"]
            x1, y1 = self._cursor
            painter.setPen(QPen(QColor("#3a7bd5"), 0, Qt.DashLine))
            painter.setBrush(QColor(58, 123, 213, 30))
            painter.drawRect(QRectF(QPointF(x0, y0), QPointF(x1, y1)).normalized())
        if self.tool != SELECT:
            cx, cy = self._cursor
            painter.setPen(QPen(QColor("#3a7bd5"), 0))
            painter.drawLine(QPointF(cx - 3, cy), QPointF(cx + 3, cy))
            painter.drawLine(QPointF(cx, cy - 3), QPointF(cx, cy + 3))

    def preview_graphic(self) -> dict[str, Any] | None:
        pts = self._pts
        cx, cy = self._cursor
        if not pts:
            return None
        if self.tool == LINE:
            return {"type": "line", "points": [list(p) for p in pts] + [[cx, cy]]}
        if self.tool == POLY:
            return {"type": "poly", "points": [list(p) for p in pts] + [[cx, cy]], "fill": self.fill}
        if self.tool == RECT:
            (x0, y0) = pts[0]
            return {"type": "rect", "at": [min(x0, cx), min(y0, cy)], "size": [abs(cx - x0), abs(cy - y0)],
                    "fill": self.fill}
        if self.tool == CIRCLE:
            (x0, y0) = pts[0]
            return {"type": "circle", "center": [x0, y0], "r": max(0.5, math.hypot(cx - x0, cy - y0)),
                    "fill": self.fill}
        if self.tool == ARC:
            (x0, y0) = pts[0]
            if len(pts) == 1:
                return {"type": "line", "points": [[x0, y0], [cx, cy]]}
            sx, sy = pts[1]
            start = se.screen_angle(x0, y0, sx, sy)
            span = (se.screen_angle(x0, y0, cx, cy) - start) % 360 or 360
            return {"type": "arc", "center": [x0, y0], "r": math.hypot(sx - x0, sy - y0), "start": start, "span": span}
        return None

    # -- mouse and keys ----------------------------------------------------------------------
    def wheelEvent(self, event) -> None:
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        new = self.transform().m11() * factor
        if 0.5 <= new <= 40:
            self.scale(factor, factor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MiddleButton:
            self._pan = event.position()
            return
        x, y = self.scene_xy(event)
        sx, sy = self.snapped(x, y)
        if event.button() == Qt.RightButton:
            self.finish_shape()
            return
        if event.button() != Qt.LeftButton:
            return
        if self.tool == SELECT:
            self._press_select(x, y, event.modifiers())
        elif self.tool in (LINE, POLY):
            if not self._pts or self._pts[-1] != (sx, sy):
                self._pts.append((sx, sy))
        elif self.tool in (RECT, CIRCLE):
            self._pts = [(sx, sy)]
        elif self.tool == ARC:
            self._pts.append((sx, sy))
            if len(self._pts) == 3:
                self._cursor = (sx, sy)
                self.finish_shape()
        elif self.tool == TEXT:
            text, ok = QInputDialog.getText(self, "Text", "Text:")
            if ok and text:
                self.editor.add_graphic({"type": "text", "at": [sx, sy], "text": text, "size": 9, "anchor": "c"})
        elif self.tool == PIN:
            idx = se.add_pin(self.data, x, y)
            if idx is None:
                self.status.emit("There is already a pin there.")
            else:
                self.selection = {("p", idx)}
                self.changed.emit("Add pin")
        self.viewport().update()

    def _press_select(self, x: float, y: float, mods) -> None:
        h = self.handle_hit(x, y)
        if h:
            self._drag = {"kind": "handle", "index": h, "start": (x, y)}
            self.editor.begin_live_edit()
            return
        target = self.hit(x, y)
        if target is None:
            if not mods & Qt.ShiftModifier:
                self.selection = set()
                self.selectionChanged.emit()
            self._drag = {"kind": "box", "start": (x, y)}
            return
        if mods & Qt.ShiftModifier:
            self.selection ^= {target}
        elif target not in self.selection:
            self.selection = {target}
        self.selectionChanged.emit()
        self._drag = {"kind": "move", "start": (x, y), "offset": (0, 0)}

    def mouseMoveEvent(self, event) -> None:
        if self._pan is not None:
            d = event.position() - self._pan
            self._pan = event.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            return
        x, y = self.scene_xy(event)
        self._cursor = (x, y) if self.tool == SELECT else self.snapped(x, y, GRID if self.tool == PIN else None)
        drag = self._drag
        if drag and drag["kind"] == "move":
            step = GRID if any(k == "p" for k, _ in self.selection) else self.snap_step
            dx, dy = x - drag["start"][0], y - drag["start"][1]
            drag["offset"] = (se.snap(dx, step), se.snap(dy, step))
        elif drag and drag["kind"] == "handle":
            gi, k = drag["index"]
            se.move_handle(self.data["graphics"][gi], k, *self.snapped(x, y))
        self.status.emit(f"x {self._cursor[0]:g}   y {self._cursor[1]:g}")
        self.viewport().update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MiddleButton:
            self._pan = None
            return
        if event.button() != Qt.LeftButton:
            return
        drag, self._drag = self._drag, None
        if drag and drag["kind"] == "move" and drag["offset"] != (0, 0):
            self.editor.move_selection(*drag["offset"])
        elif drag and drag["kind"] == "handle":
            self.editor.end_live_edit("Reshape")
        elif drag and drag["kind"] == "box":
            x0, y0 = drag["start"]
            x1, y1 = self.scene_xy(event)
            box = QRectF(QPointF(x0, y0), QPointF(x1, y1)).normalized()
            if box.width() > 1 or box.height() > 1:
                for i, g in enumerate(self.data.get("graphics", [])):
                    gx0, gy0, gx1, gy1 = se.bounds(g)
                    if box.contains(QRectF(gx0, gy0, gx1 - gx0, gy1 - gy0)):
                        self.selection.add(("g", i))
                for i, p in enumerate(self.data.get("pins", [])):
                    if box.contains(QPointF(*p["at"])):
                        self.selection.add(("p", i))
                self.selectionChanged.emit()
        elif self.tool in (RECT, CIRCLE) and self._pts:
            self._cursor = self.snapped(*self.scene_xy(event))
            self.finish_shape()
        self.viewport().update()

    def mouseDoubleClickEvent(self, event) -> None:
        if self.tool in (LINE, POLY):
            pt = self.snapped(*self.scene_xy(event))
            if not self._pts or self._pts[-1] != pt:
                self._pts.append(pt)
            self.finish_shape()
            return
        if self.tool == SELECT:
            target = self.hit(*self.scene_xy(event))
            if target:
                self.selection = {target}
                self.editor.edit_item(target)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key in (Qt.Key_Return, Qt.Key_Enter):
            self.finish_shape()
        elif key == Qt.Key_Escape:
            if self._pts:
                self._pts = []
            else:
                self.selection = set()
                self.editor.set_tool(SELECT)
            self.selectionChanged.emit()
        elif key in (Qt.Key_Delete, Qt.Key_Backspace):
            self.editor.delete_selection()
        else:
            super().keyPressEvent(event)
        self.viewport().update()

    def finish_shape(self) -> None:
        pts = self._pts
        g = None
        if self.tool == LINE and len(pts) >= 2:
            g = {"type": "line", "points": [list(p) for p in pts]}
        elif self.tool == POLY and len(pts) >= 3:
            g = {"type": "poly", "points": [list(p) for p in pts], "fill": self.fill}
        elif self.tool in (RECT, CIRCLE, ARC) and pts:
            g = self.preview_graphic()
            if g and ((g["type"] == "rect" and (g["size"][0] == 0 or g["size"][1] == 0))
                      or (g["type"] == "circle" and g["r"] < 1)
                      or (self.tool == ARC and len(pts) < 3)):
                g = None
        if g:
            for key in ("r", "start", "span"):
                if key in g:
                    g[key] = se.round_coord(g[key])
            self.editor.add_graphic(g)
        if self.tool != ARC or len(pts) >= 3 or g:
            self._pts = []
        self.viewport().update()


class SymbolEditor(QDialog):
    """Edit one symbol. ``saved`` is emitted with the written file's path."""

    saved = Signal(str)
    _dxf_folder = ""   # where the last DXF file came from, kept while the app runs

    def __init__(self, data: dict[str, Any], *, folder: Path, existing_ids: set[str],
                 categories: list[str], locked_id: bool = False, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Symbol Editor")
        self.resize(1300, 820)
        self.data = se.clean_copy(data)
        self.data.setdefault("netlist", {})
        self.folder = Path(folder)
        self.existing_ids = set(existing_ids)
        self.original_id = self.data.get("id", "")
        self.locked_id = locked_id  # built-in symbol: must be saved under a new id
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._live: str | None = None
        self._last_snapshot: str | None = None
        self._loading = False
        self._categories = sorted(set(categories) | {"Custom"})
        self.saved_path: Path | None = None

        self.canvas = SymbolCanvas(self)
        self.canvas.changed.connect(self._after_canvas_edit)
        self.canvas.selectionChanged.connect(self._selection_changed)
        self.canvas.status.connect(lambda m: self.status.setText(m))

        tb = QToolBar()
        group = QActionGroup(self)
        self.tool_actions: dict[str, QAction] = {}
        for tool, name in TOOL_NAMES.items():
            act = QAction(f"{name} ({TOOL_KEYS[tool]})", self, checkable=True)
            act.setShortcut(QKeySequence(TOOL_KEYS[tool]))
            act.setToolTip(TOOL_HINTS[tool])
            act.triggered.connect(lambda _=False, t=tool: self.set_tool(t))
            group.addAction(act)
            tb.addAction(act)
            self.tool_actions[tool] = act
        tb.addSeparator()
        self.fill_box = QCheckBox("Filled")
        self.fill_box.setToolTip("Fill new polygons, rectangles and circles; also applies to the selection")
        self.fill_box.toggled.connect(self._fill_toggled)
        tb.addWidget(self.fill_box)
        tb.addSeparator()
        tb.addWidget(QLabel(" Snap "))
        self.snap_combo = QComboBox()
        self.snap_combo.addItems(["1", "2", "5", "10"])
        self.snap_combo.setCurrentText("5")
        self.snap_combo.setToolTip("Grid step for drawing. Pins always snap to 10.")
        self.snap_combo.currentTextChanged.connect(self._snap_changed)
        tb.addWidget(self.snap_combo)
        tb.addSeparator()
        self.act_undo = QAction("Undo", self, shortcut=QKeySequence.Undo, triggered=self.undo)
        self.act_redo = QAction("Redo", self, shortcut=QKeySequence("Ctrl+Y"), triggered=self.redo)
        self.act_delete = QAction("Delete", self, triggered=self.delete_selection)
        self.act_select_all = QAction("Select All", self, shortcut=QKeySequence.SelectAll, triggered=self.select_all)
        self.act_fit = QAction("Fit", self, shortcut=QKeySequence("F"), triggered=self.fit)
        tb.addActions([self.act_undo, self.act_redo, self.act_delete, self.act_fit])
        self.addAction(self.act_select_all)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._symbol_tab(), "Symbol")
        self.tabs.addTab(self._pins_tab(), "Pins")
        self.tabs.addTab(self._props_tab(), "Properties")
        self.tabs.addTab(self._netlist_tab(), "SPICE")

        self.issues = QLabel()
        self.issues.setWordWrap(True)
        self.status = QLabel(TOOL_HINTS[SELECT])
        self.status.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        self.save_button = buttons.button(QDialogButtonBox.Save)
        self.import_button = buttons.addButton("Import DXF…", QDialogButtonBox.ActionRole)
        self.import_button.setAutoDefault(False)
        self.import_button.setShortcut(QKeySequence("Ctrl+I"))
        self.import_button.setToolTip("Bring in artwork drawn in another tool (Ctrl+I)")
        self.import_button.clicked.connect(lambda: self.import_dxf())

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(tb)
        ll.addWidget(self.canvas, 1)
        ll.addWidget(self.status)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.tabs, 1)
        rl.addWidget(self.issues)
        split = self.split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        # Tabs take about 36% of the width (was 40%), leaving more room for the canvas.
        split.setStretchFactor(0, 16)
        split.setStretchFactor(1, 9)
        lay = QVBoxLayout(self)
        lay.addWidget(split, 1)
        lay.addWidget(buttons)

        self.set_tool(SELECT)
        self._load_forms()
        self._refresh()
        self._fit_to_screen()
        self.fit()

    def _fit_to_screen(self) -> None:
        """Keep the first size within the screen (laptops are often 1366 or 1280 wide)."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        self.resize(min(self.width(), int(avail.width() * 0.95)),
                    min(self.height(), int(avail.height() * 0.9)))
        width = self.width()
        self.split.setSizes([round(width * 0.64), round(width * 0.36)])

    # -- side panels ---------------------------------------------------------------------
    def _symbol_tab(self) -> QWidget:
        w = QWidget()
        f = QFormLayout(w)
        self.f_id = QLineEdit()
        self.f_name = QLineEdit()
        self.f_category = QComboBox(editable=True)
        self.f_category.addItems(self._categories)
        self.f_prefix = QLineEdit()
        self.f_kind = QComboBox()
        self.f_kind.addItems(["element", "ground", "label"])
        self.f_label = QComboBox()
        self.f_label.addItems(list(se.LABEL_SIDES))
        self.f_tag = QLineEdit()
        self.f_desc = QPlainTextEdit()
        self.f_desc.setMaximumHeight(90)
        f.addRow("Id", self.f_id)
        f.addRow("Name", self.f_name)
        f.addRow("Category", self.f_category)
        f.addRow("Reference prefix", self.f_prefix)
        f.addRow("Kind", self.f_kind)
        f.addRow("Labels go", self.f_label)
        f.addRow("Tag", self.f_tag)
        f.addRow("Description", self.f_desc)
        hint = QLabel("Element: an ordinary part. Ground: always net 0. Label: joins nets by its 'net' property.")
        hint.setWordWrap(True)
        f.addRow(hint)
        for edit in (self.f_id, self.f_name, self.f_prefix, self.f_tag):
            edit.editingFinished.connect(self._symbol_fields_changed)
        self.f_category.currentTextChanged.connect(self._symbol_fields_changed)
        self.f_kind.currentTextChanged.connect(self._symbol_fields_changed)
        self.f_label.currentTextChanged.connect(self._symbol_fields_changed)
        self.f_desc.textChanged.connect(self._symbol_fields_changed)
        return w

    def _pins_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.pin_table = QTableWidget(0, 4)
        self.pin_table.setHorizontalHeaderLabels(["Number", "Name", "X", "Y"])
        self.pin_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.pin_table.itemChanged.connect(self._pin_table_changed)
        self.pin_table.itemSelectionChanged.connect(self._pin_table_selected)
        lay.addWidget(self.pin_table)
        row = QHBoxLayout()
        renumber = QPushButton("Renumber 1…n")
        renumber.setToolTip("Number pins in table order; SPICE placeholders follow")
        renumber.clicked.connect(self._renumber)
        up = QPushButton("Move up")
        up.clicked.connect(lambda: self._move_pin(-1))
        down = QPushButton("Move down")
        down.clicked.connect(lambda: self._move_pin(1))
        row.addWidget(up)
        row.addWidget(down)
        row.addWidget(renumber)
        row.addStretch()
        lay.addLayout(row)
        note = QLabel("Add pins with the Pin tool. Pin numbers are what {n1}, {n2}… mean in the SPICE template.")
        note.setWordWrap(True)
        lay.addWidget(note)
        return w

    PROP_COLUMNS = ["key", "label", "default", "unit", "numeric", "required", "show", "choices"]

    def _props_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.prop_table = QTableWidget(0, len(self.PROP_COLUMNS))
        self.prop_table.setHorizontalHeaderLabels(["Key", "Label", "Default", "Unit", "Numeric", "Required",
                                                   "Show", "Choices (comma-separated)"])
        self.prop_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.prop_table.horizontalHeader().setStretchLastSection(True)
        self.prop_table.itemChanged.connect(self._prop_table_changed)
        lay.addWidget(self.prop_table)
        row = QHBoxLayout()
        add = QPushButton("Add property")
        add.clicked.connect(self._add_prop)
        rm = QPushButton("Remove property")
        rm.clicked.connect(self._remove_prop)
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch()
        lay.addLayout(row)
        note = QLabel("Numeric: checked as a value like 4.7k. Required: the checks report it when empty. "
                      "Show: printed beside the part on the schematic.")
        note.setWordWrap(True)
        lay.addWidget(note)
        return w

    def _netlist_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        # Long help texts wrap: an unwrapped label sets the panel's minimum width to the
        # whole line, which pushed the dialog wider than a laptop screen.
        intro = QLabel("SPICE template ({refdes}, {n1}… for pin nets, {key} for properties, "
                       "[ … ] for optional parts, [[ ]] for literal brackets). Leave empty for a part "
                       "that only goes to the JSON circuit. A JSON object picks a line by a property.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.f_spice = QPlainTextEdit()
        self.f_spice.setPlaceholderText("{refdes} {n1} {n2} {value}")
        font = self.f_spice.font()
        font.setFamily("Monospace")
        self.f_spice.setFont(font)
        self.f_spice.textChanged.connect(self._spice_changed)
        lay.addWidget(self.f_spice, 1)
        preview_label = QLabel("Preview for one part (pin N on net N<N>, default property values):")
        preview_label.setWordWrap(True)
        lay.addWidget(preview_label)
        self.spice_preview = QPlainTextEdit(readOnly=True)
        self.spice_preview.setFont(font)
        self.spice_preview.setMaximumHeight(110)
        lay.addWidget(self.spice_preview)
        row = QHBoxLayout()
        row.addWidget(QLabel("Simulate as"))
        self.f_type = QLineEdit()
        self.f_type.setPlaceholderText("this symbol's own id")
        self.f_type.setToolTip("The part type rfsim and cktsim treat this symbol as, such as resistor.\n"
                               "The pins must keep the numbers and names of that part.")
        self.f_type.textEdited.connect(self._type_changed)
        row.addWidget(self.f_type, 1)
        lay.addLayout(row)
        return w

    # -- loading forms from data -----------------------------------------------------------
    def _load_forms(self) -> None:
        self._loading = True
        d = self.data
        self.f_id.setText(d.get("id", ""))
        self.f_id.setReadOnly(False)
        self.f_name.setText(d.get("name", ""))
        self.f_category.setCurrentText(d.get("category", "Custom"))
        self.f_prefix.setText(d.get("refPrefix", ""))
        self.f_kind.setCurrentText(d.get("kind", "element"))
        self.f_label.setCurrentText(se.label_side(d))
        self.f_tag.setText(d.get("tag", ""))
        if self.f_desc.toPlainText() != d.get("description", ""):
            self.f_desc.setPlainText(d.get("description", ""))
        tpl = d.get("netlist", {}).get("spice", "")
        text = json.dumps(tpl, indent=2, ensure_ascii=False) if isinstance(tpl, dict) else (tpl or "")
        if self.f_spice.toPlainText() != text:
            self.f_spice.setPlainText(text)
        part_type = d.get("netlist", {}).get("type", "")
        if self.f_type.text().strip() != part_type:
            self.f_type.setText(part_type)
        self._fill_pin_table()
        self._fill_prop_table()
        self._loading = False

    def _fill_pin_table(self) -> None:
        self._loading, was = True, self._loading
        pins = self.data.get("pins", [])
        self.pin_table.setRowCount(len(pins))
        for r, p in enumerate(pins):
            for c, v in enumerate([p["number"], p.get("name", ""), p["at"][0], p["at"][1]]):
                self.pin_table.setItem(r, c, QTableWidgetItem(str(v)))
        self._loading = was

    def _fill_prop_table(self) -> None:
        self._loading, was = True, self._loading
        props = self.data.get("props", [])
        self.prop_table.setRowCount(len(props))
        for r, p in enumerate(props):
            for c, key in enumerate(self.PROP_COLUMNS):
                if key in ("numeric", "required", "show"):
                    it = QTableWidgetItem()
                    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                    it.setCheckState(Qt.Checked if p.get(key) else Qt.Unchecked)
                elif key == "choices":
                    it = QTableWidgetItem(", ".join(p.get("choices", [])))
                else:
                    it = QTableWidgetItem(str(p.get(key, "")))
                self.prop_table.setItem(r, c, it)
        self._loading = was

    # -- undo ----------------------------------------------------------------------------------
    def _snapshot(self) -> str:
        return json.dumps(self.data, sort_keys=True)

    def _push_undo(self, before: str) -> None:
        if before != self._snapshot():
            self._undo.append(before)
            self._redo.clear()

    def begin_live_edit(self) -> None:
        self._live = self._snapshot()

    def end_live_edit(self, _description: str) -> None:
        if self._live is not None:
            self._push_undo(self._live)
        self._live = None
        self._refresh()

    def _restore(self, snap: str) -> None:
        self.data = json.loads(snap)
        self.canvas.selection = set()
        self._load_forms()
        self._refresh()

    def undo(self) -> None:
        if self._undo:
            self._redo.append(self._snapshot())
            self._restore(self._undo.pop())

    def redo(self) -> None:
        if self._redo:
            self._undo.append(self._snapshot())
            self._restore(self._redo.pop())

    def _edit(self, fn) -> None:
        """Run fn() as one undoable change of self.data."""
        before = self._snapshot()
        fn()
        self._push_undo(before)
        self._refresh()

    # -- operations used by the canvas ----------------------------------------------------------
    def set_tool(self, tool: str) -> None:
        self.tool_actions[tool].setChecked(True)
        self.canvas.set_tool(tool)
        self.canvas.setFocus()

    def add_graphic(self, g: dict[str, Any]) -> None:
        self._edit(lambda: self.data.setdefault("graphics", []).append(g))
        self.canvas.selection = {("g", len(self.data["graphics"]) - 1)}
        self._refresh()

    def move_selection(self, dx: float, dy: float) -> None:
        def fn():
            for kind, i in self.canvas.selection:
                if kind == "g":
                    se.translate(self.data["graphics"][i], dx, dy)
                else:
                    p = self.data["pins"][i]
                    p["at"] = [int(p["at"][0] + dx), int(p["at"][1] + dy)]
        self._edit(fn)
        self._fill_pin_table()

    def delete_selection(self) -> None:
        sel = self.canvas.selection
        if not sel:
            return

        def fn():
            g_idx = {i for k, i in sel if k == "g"}
            p_idx = {i for k, i in sel if k == "p"}
            self.data["graphics"] = [g for i, g in enumerate(self.data.get("graphics", [])) if i not in g_idx]
            self.data["pins"] = [p for i, p in enumerate(self.data.get("pins", [])) if i not in p_idx]
        self.canvas.selection = set()
        self._edit(fn)
        self._fill_pin_table()

    def select_all(self) -> None:
        self.canvas.selection = {("g", i) for i in range(len(self.data.get("graphics", [])))} | {
            ("p", i) for i in range(len(self.data.get("pins", [])))}
        self._selection_changed()
        self.canvas.viewport().update()

    def edit_item(self, target: tuple[str, int]) -> None:
        kind, i = target
        if kind == "p":
            p = self.data["pins"][i]
            name, ok = QInputDialog.getText(self, "Pin", f"Name of pin {p['number']}:", text=str(p.get("name", "")))
            if ok:
                self._edit(lambda: p.__setitem__("name", name or str(p["number"])))
                self._fill_pin_table()
            return
        g = self.data["graphics"][i]
        if g["type"] == "text":
            dlg = QDialog(self)
            dlg.setWindowTitle("Text")
            f = QFormLayout(dlg)
            text = QLineEdit(g.get("text", ""))
            size = QSpinBox(minimum=3, maximum=40, value=int(g.get("size", 9)))
            anchor = QComboBox()
            anchor.addItems(["left", "centre", "right"])
            anchor.setCurrentIndex({"l": 0, "c": 1, "r": 2}[g.get("anchor", "c")])
            f.addRow("Text", text)
            f.addRow("Size", size)
            f.addRow("Anchored at its", anchor)
            bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            bb.accepted.connect(dlg.accept)
            bb.rejected.connect(dlg.reject)
            f.addRow(bb)
            if dlg.exec() and text.text():
                self._edit(lambda: g.update(text=text.text(), size=size.value(),
                                            anchor="lcr"[anchor.currentIndex()]))

    # -- signals ------------------------------------------------------------------------------------
    def _after_canvas_edit(self, _description: str) -> None:
        # The canvas has already changed self.data (adding a pin); record the step.
        if self._last_snapshot is not None:
            self._push_undo(self._last_snapshot)
        self._fill_pin_table()
        self._refresh()

    def _selection_changed(self) -> None:
        sel_g = [self.data["graphics"][i] for k, i in self.canvas.selection if k == "g"]
        fillable = [g for g in sel_g if g["type"] in ("poly", "rect", "circle")]
        if fillable:
            self.fill_box.blockSignals(True)
            self.fill_box.setChecked(all(g.get("fill") for g in fillable))
            self.fill_box.blockSignals(False)
        self._loading = True
        self.pin_table.clearSelection()
        for k, i in self.canvas.selection:
            if k == "p":
                self.pin_table.selectRow(i)
        self._loading = False

    def _fill_toggled(self, on: bool) -> None:
        self.canvas.fill = on
        targets = [self.data["graphics"][i] for k, i in self.canvas.selection
                   if k == "g" and self.data["graphics"][i]["type"] in ("poly", "rect", "circle")]
        if targets:
            self._edit(lambda: [g.__setitem__("fill", on) for g in targets])

    def _snap_changed(self, text: str) -> None:
        self.canvas.snap_step = float(text)
        self.canvas.viewport().update()

    def _symbol_fields_changed(self, *_args) -> None:
        if self._loading:
            return

        def fn():
            d = self.data
            d["id"] = self.f_id.text().strip()
            d["name"] = self.f_name.text().strip()
            d["category"] = self.f_category.currentText().strip() or "Custom"
            d["refPrefix"] = self.f_prefix.text().strip()
            kind = self.f_kind.currentText()
            if kind == "element":
                d.pop("kind", None)
            else:
                d["kind"] = kind
            d["labelAt"] = list(se.LABEL_SIDES[self.f_label.currentText()])
            for key, value in (("tag", self.f_tag.text().strip()), ("description", self.f_desc.toPlainText().strip())):
                if value:
                    d[key] = value
                else:
                    d.pop(key, None)
        self._edit(fn)

    def _pin_table_changed(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        r, c = item.row(), item.column()
        p = self.data["pins"][r]
        text = item.text().strip()

        def fn():
            if c == 0 and text.isdigit():
                p["number"] = int(text)
            elif c == 1:
                p["name"] = text or str(p["number"])
            elif c in (2, 3):
                try:
                    p["at"][c - 2] = int(se.snap(float(text), GRID))
                except ValueError:
                    pass
        self._edit(fn)
        self._fill_pin_table()

    def _pin_table_selected(self) -> None:
        if self._loading:
            return
        rows = {i.row() for i in self.pin_table.selectedIndexes()}
        self.canvas.selection = {("p", r) for r in rows}
        self.canvas.viewport().update()

    def _move_pin(self, step: int) -> None:
        r = self.pin_table.currentRow()
        pins = self.data.get("pins", [])
        if r < 0 or not 0 <= r + step < len(pins):
            return
        self._edit(lambda: pins.insert(r + step, pins.pop(r)))
        self._fill_pin_table()
        self.pin_table.selectRow(r + step)

    def _renumber(self) -> None:
        self._edit(lambda: se.renumber_pins(self.data))
        self._load_forms()

    def _prop_table_changed(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        r, c = item.row(), item.column()
        key = self.PROP_COLUMNS[c]
        p = self.data["props"][r]

        def fn():
            if key in ("numeric", "required", "show"):
                if item.checkState() == Qt.Checked:
                    p[key] = True
                else:
                    p.pop(key, None)
            elif key == "choices":
                choices = [s.strip() for s in item.text().split(",") if s.strip()]
                if choices:
                    p["choices"] = choices
                else:
                    p.pop("choices", None)
            elif key in ("unit",) and not item.text().strip():
                p.pop(key, None)
            else:
                p[key] = item.text().strip()
        self._edit(fn)

    def _add_prop(self) -> None:
        keys = {p.get("key") for p in self.data.get("props", [])}
        key = "value" if "value" not in keys else next(f"param{i}" for i in range(1, 1000) if f"param{i}" not in keys)
        self._edit(lambda: self.data.setdefault("props", []).append({"key": key, "label": key.title(), "default": ""}))
        self._fill_prop_table()
        self.prop_table.setCurrentCell(self.prop_table.rowCount() - 1, 0)

    def _remove_prop(self) -> None:
        r = self.prop_table.currentRow()
        if r < 0:
            return
        self._edit(lambda: self.data["props"].pop(r))
        self._fill_prop_table()

    def _type_changed(self, text: str) -> None:
        def fn() -> None:
            netlist = self.data.setdefault("netlist", {})
            netlist.pop("type", None)
            if text.strip():
                netlist["type"] = text.strip()

        self._edit(fn)

    def _spice_changed(self) -> None:
        if self._loading:
            return
        text = self.f_spice.toPlainText()
        value: Any = text
        if text.lstrip().startswith("{") and text.rstrip().endswith("}") and '"by"' in text:
            try:
                value = json.loads(text)
            except json.JSONDecodeError:
                value = text
        self._edit(lambda: self.data.setdefault("netlist", {}).__setitem__("spice", value))

    # -- view state ---------------------------------------------------------------------------------
    def _refresh(self) -> None:
        self._last_snapshot = self._snapshot()
        self.act_undo.setEnabled(bool(self._undo))
        self.act_redo.setEnabled(bool(self._redo))
        errors, warnings = self.check()
        lines = [f"<span style='color:#b3261e'>✖ {e}</span>" for e in errors]
        lines += [f"<span style='color:#8a6d00'>⚠ {w}</span>" for w in warnings]
        self.issues.setText("<br>".join(lines) or "<span style='color:#2f7d32'>✔ Ready to save</span>")
        self.save_button.setEnabled(not errors)
        self.spice_preview.setPlainText(se.preview_spice(self.data))
        self.canvas.viewport().update()

    def check(self) -> tuple[list[str], list[str]]:
        errors, warnings = se.check_symbol(self.data)
        sid = self.data.get("id", "")
        if self.locked_id and sid == self.original_id:
            errors.append("This is a built-in symbol: give it a new id to save your version.")
        elif sid != self.original_id and sid in self.existing_ids:
            errors.append(f"A symbol with id '{sid}' already exists.")
        return errors, warnings

    def extent(self) -> tuple[float, float, float, float]:
        """Bounding box of the drawing and pins, at least 20 x 20 around the origin."""
        xs, ys = [-10.0, 10.0], [-10.0, 10.0]
        for g in self.data.get("graphics", []):
            x0, y0, x1, y1 = se.bounds(g)
            xs += [x0, x1]
            ys += [y0, y1]
        for p in self.data.get("pins", []):
            xs.append(p["at"][0])
            ys.append(p["at"][1])
        return min(xs), min(ys), max(xs), max(ys)

    def fit(self) -> None:
        rect = QRectF(-20, -20, 40, 40)
        for g in self.data.get("graphics", []):
            x0, y0, x1, y1 = se.bounds(g)
            rect = rect.united(QRectF(x0, y0, x1 - x0, y1 - y0))
        for p in self.data.get("pins", []):
            rect = rect.united(QRectF(p["at"][0] - 5, p["at"][1] - 5, 10, 10))
        self.canvas.fitInView(rect.adjusted(-25, -25, 25, 25), Qt.KeepAspectRatio)

    # -- importing artwork ----------------------------------------------------------------------------
    def import_dxf(self, path: Path | None = None) -> bool:
        """Add the artwork of a DXF file to the symbol, asking for the file and the scale."""
        if path is None:
            name, _ = QFileDialog.getOpenFileName(self, "Import DXF", self._dxf_folder,
                                                  "DXF drawings (*.dxf *.DXF);;All files (*)")
            if not name:
                return False
            path = Path(name)
            SymbolEditor._dxf_folder = str(path.parent)
        try:
            drawing = dxf.read_dxf(path.read_bytes())
            if not drawing.shapes:
                raise dxf.DxfError("There is no artwork to import in this file.")
            dlg = DxfImportDialog(drawing, path.name, self)
        except (OSError, dxf.DxfError) as exc:
            QMessageBox.warning(self, "Import DXF", f"Could not import {path.name}:\n\n{exc}")
            return False
        if not dlg.exec():
            return False
        self.add_artwork(dlg.art.graphics, dlg.pins(), path.stem)
        return True

    def add_artwork(self, graphics: list[dict[str, Any]], pins: list[tuple[int, int]], name: str = "") -> None:
        """Add graphics and pins as one undoable step and select them, ready to move."""
        blank = not self.data.get("graphics") and not self.data.get("pins")
        first = len(self.data.get("graphics", []))
        added: set[tuple[str, int]] = {("g", first + i) for i in range(len(graphics))}

        def fn():
            self.data.setdefault("graphics", []).extend(copy.deepcopy(graphics))
            for x, y in pins:
                idx = se.add_pin(self.data, x, y)
                if idx is not None:
                    added.add(("p", idx))
            # With a lead out of each side, a label on the right would sit on the wire.
            if blank and len(pins) == 2 and pins[0][1] == pins[1][1]:
                self.data["labelAt"] = list(se.LABEL_SIDES["above"])
            # A new symbol still under its placeholder name takes the file's name.
            if blank and name and self.data.get("name") == se.blank_symbol()["name"]:
                self.data["name"] = name
                self.data["id"] = self._free_id(name) or self.data["id"]
        self.set_tool(SELECT)
        self._edit(fn)
        self._load_forms()
        self.canvas.selection = added
        self._selection_changed()
        self.fit()

    def _free_id(self, name: str) -> str:
        base = re.sub(r"[^a-z0-9_\-]+", "_", name.lower()).strip("_")
        sid, n = base, 2
        while base and sid in self.existing_ids:
            sid, n = f"{base}_{n}", n + 1
        return sid

    # -- saving ---------------------------------------------------------------------------------------
    def target_path(self) -> Path:
        return self.folder / f"{self.data['id']}.json"

    def save(self) -> bool:
        errors, _warnings = self.check()
        if errors:
            QMessageBox.warning(self, "Symbol Editor", "Fix these first:\n\n" + "\n".join(errors))
            return False
        path = self.target_path()
        self.folder.mkdir(parents=True, exist_ok=True)
        text = json.dumps(se.clean_copy(self.data), indent=2, ensure_ascii=False) + "\n"
        try:
            path.write_text(text, encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, "Symbol Editor", f"Could not save {path}:\n\n{exc}")
            return False
        self.saved_path = path
        self.saved.emit(str(path))
        self.accept()
        return True

    def reject(self) -> None:
        if self._undo and QMessageBox.question(
                self, "Symbol Editor", "Discard your changes to this symbol?",
                QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Discard:
            return
        super().reject()
