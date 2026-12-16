"""Drawing symbols with QPainter (shared by the canvas and the palette)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QTransform,
)

from ..core.geometry import orient, orientation_matrix
from ..core.symbols import SymbolDef

SYMBOL_COLOR = QColor("#7a1f1f")
WIRE_COLOR = QColor("#1b5fa8")
TEXT_COLOR = QColor("#1f2d3d")
SELECT_COLOR = QColor("#ff8c00")
PIN_OPEN_COLOR = QColor("#d0302f")
HIGHLIGHT_COLOR = QColor("#2fa84f")
BACKGROUND = QColor("#fbfbf8")
GRID_COLOR = QColor("#c9c9c0")

LINE_WIDTH = 1.6
TEXT_FONT = QFont("Sans Serif")
TEXT_FONT.setPixelSize(9)


def orientation_transform(rotation: int, mirror: bool) -> QTransform:
    m11, m12, m21, m22 = orientation_matrix(rotation, mirror)
    return QTransform(m11, m12, m21, m22, 0, 0)


def _pt(p) -> QPointF:
    return QPointF(float(p[0]), float(p[1]))


def graphics_path(sym: SymbolDef) -> QPainterPath:
    """Outline of all non-text graphics in symbol-local coordinates."""
    path = QPainterPath()
    for g in sym.graphics:
        t = g["type"]
        if t in ("line", "poly"):
            pts = [_pt(p) for p in g["points"]]
            if not pts:
                continue
            path.moveTo(pts[0])
            for p in pts[1:]:
                path.lineTo(p)
            if t == "poly":
                path.closeSubpath()
        elif t == "rect":
            x, y = g["at"]
            w, h = g["size"]
            path.addRect(QRectF(x, y, w, h))
        elif t == "circle":
            cx, cy = g["center"]
            r = g["r"]
            path.addEllipse(QPointF(cx, cy), r, r)
        elif t == "arc":
            cx, cy = g["center"]
            r = g["r"]
            rect = QRectF(cx - r, cy - r, 2 * r, 2 * r)
            path.arcMoveTo(rect, g["start"])
            path.arcTo(rect, g["start"], g["span"])
    return path


def symbol_bounds(sym: SymbolDef) -> QRectF:
    rect = graphics_path(sym).boundingRect()
    for p in sym.pins:
        rect = rect.united(QRectF(p.x - 1, p.y - 1, 2, 2))
    return rect


def draw_symbol(painter: QPainter, sym: SymbolDef, rotation: int = 0, mirror: bool = False,
                color: QColor = SYMBOL_COLOR, width: float = LINE_WIDTH) -> None:
    """Draw a symbol at the painter's origin with the given orientation."""
    painter.save()
    painter.setTransform(orientation_transform(rotation, mirror), True)
    pen = QPen(color, width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    for g in sym.graphics:
        t = g["type"]
        fill = g.get("fill", False)
        painter.setBrush(QBrush(color) if fill else Qt.NoBrush)
        if t == "line":
            painter.drawPolyline(QPolygonF([_pt(p) for p in g["points"]]))
        elif t == "poly":
            painter.drawPolygon(QPolygonF([_pt(p) for p in g["points"]]))
        elif t == "rect":
            x, y = g["at"]
            w, h = g["size"]
            painter.drawRect(QRectF(x, y, w, h))
        elif t == "circle":
            cx, cy = g["center"]
            painter.drawEllipse(QPointF(cx, cy), g["r"], g["r"])
        elif t == "arc":
            cx, cy = g["center"]
            r = g["r"]
            painter.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(g["start"] * 16), int(g["span"] * 16))
    painter.restore()
    # Text stays upright and readable whatever the orientation.
    for g in sym.graphics:
        if g["type"] != "text":
            continue
        x, y = orient(g["at"][0], g["at"][1], rotation, mirror)
        font = QFont(TEXT_FONT)
        font.setPixelSize(int(g.get("size", 9)))
        anchor = g.get("anchor", "c")
        if anchor in ("l", "r"):
            # "l" means the text runs towards +x in the symbol's own frame;
            # keep it running the same way after rotation and mirroring.
            sign = 1 if anchor == "l" else -1
            dx, dy = orient(sign, 0, rotation, mirror)
            if dx > 0.5:
                anchor = "l"
            elif dx < -0.5:
                anchor = "r"
            else:
                anchor = "c"
                y += dy * font.pixelSize() * 0.6
        draw_text(painter, x, y, g["text"], anchor, color, font)


def draw_text(painter: QPainter, x: float, y: float, text: str, anchor: str = "l",
              color: QColor = TEXT_COLOR, font: QFont | None = None) -> QRectF:
    font = font or TEXT_FONT
    fm = QFontMetricsF(font)
    w = fm.horizontalAdvance(text)
    if anchor == "c":
        left = x - w / 2
    elif anchor == "r":
        left = x - w
    else:
        left = x
    baseline = y + (fm.ascent() - fm.descent()) / 2
    painter.setFont(font)
    painter.setPen(QPen(color))
    painter.drawText(QPointF(left, baseline), text)
    return QRectF(left, baseline - fm.ascent(), w, fm.height())


def symbol_icon(sym: SymbolDef, size: int = 36) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    b = symbol_bounds(sym).adjusted(-3, -3, 3, 3)
    scale = min(size / b.width(), size / b.height(), 0.6)
    p.translate(size / 2, size / 2)
    p.scale(scale, scale)
    p.translate(-b.center())
    draw_symbol(p, sym, width=LINE_WIDTH / max(scale, 0.3) * 0.6)
    p.end()
    return QIcon(pix)
