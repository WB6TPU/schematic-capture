"""Dialog for bringing DXF artwork into the symbol editor: preview, scale, rotation and pins."""

from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core import dxf
from ..core import symbol_edit as se
from ..core.geometry import GRID
from .render import BACKGROUND, GRID_COLOR, LINE_WIDTH, PIN_OPEN_COLOR, draw_symbol

SKIPPED_NAMES = {"ATTRIB": "attribute text", "DIMENSION": "dimension", "HATCH": "pattern fill",
                 "INSERT": "missing block", "POINT": "point"}


class _Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 300)
        self.art: dxf.Artwork | None = None
        self.show_pins = True

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), BACKGROUND)
        if not self.art or not self.art.graphics:
            return
        p.setRenderHint(QPainter.Antialiasing)
        boxes = [se.bounds(g) for g in self.art.graphics]
        area = QRectF(QPointF(min(b[0] for b in boxes), min(b[1] for b in boxes)),
                      QPointF(max(b[2] for b in boxes), max(b[3] for b in boxes))).adjusted(-GRID, -GRID, GRID, GRID)
        scale = min(self.width() / area.width(), self.height() / area.height())
        p.translate(self.width() / 2, self.height() / 2)
        p.scale(scale, scale)
        p.translate(-area.center())
        if scale * GRID >= 5:
            pen = QPen(GRID_COLOR, 2)
            pen.setCosmetic(True)
            p.setPen(pen)
            half_w, half_h = self.width() / scale / 2, self.height() / scale / 2
            c = area.center()
            p.drawPoints([QPointF(x * GRID, y * GRID)
                          for x in range(int((c.x() - half_w) // GRID), int((c.x() + half_w) // GRID) + 2)
                          for y in range(int((c.y() - half_h) // GRID), int((c.y() + half_h) // GRID) + 2)])
        draw_symbol(p, SimpleNamespace(graphics=self.art.graphics), width=LINE_WIDTH)
        if self.show_pins:
            p.setPen(QPen(PIN_OPEN_COLOR, 0.8))
            p.setBrush(Qt.NoBrush)
            for x, y in self.art.pins:
                p.drawEllipse(QPointF(x, y), 2.2, 2.2)


class DxfImportDialog(QDialog):
    """Choose how a drawing becomes symbol artwork. ``art`` holds the result."""

    def __init__(self, drawing: dxf.Drawing, file_name: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Import DXF: {file_name}" if file_name else "Import DXF")
        self.drawing = drawing
        self.suggested = dxf.suggest_scale(drawing)
        self.preview = _Preview()

        self.scale_box = QDoubleSpinBox(decimals=4, minimum=0.0001, maximum=1_000_000, value=self.suggested)
        self.scale_box.setStepType(QDoubleSpinBox.AdaptiveDecimalStepType)
        self.scale_box.setToolTip("Symbol units for each unit in the DXF file. The pin grid is 10 symbol units.")
        reset = QPushButton("Suggested", autoDefault=False)
        reset.clicked.connect(lambda: self.scale_box.setValue(self.suggested))
        row = QHBoxLayout()
        row.addWidget(self.scale_box, 1)
        row.addWidget(reset)
        self.rotation_box = QComboBox()
        self.rotation_box.addItems(["0°", "90°", "180°", "270°"])
        self.rotation_box.setToolTip("Turns the artwork counter-clockwise")
        self.join_box = QCheckBox("Join lines that meet end to end", checked=True)
        self.join_box.setToolTip("Makes outlines and arrowheads one shape, so they move together and can be filled")
        self.pins_box = QCheckBox("Add pins at the ends of leads", checked=True)
        self.info = QLabel()
        self.info.setWordWrap(True)

        form = QFormLayout()
        form.addRow("Scale", row)
        form.addRow("Rotate", self.rotation_box)
        form.addRow(self.join_box)
        form.addRow(self.pins_box)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Import")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(self.preview, 1)
        lay.addLayout(form)
        lay.addWidget(self.info)
        lay.addWidget(self.buttons)

        self.scale_box.valueChanged.connect(self._update)
        self.rotation_box.currentIndexChanged.connect(self._update)
        self.join_box.toggled.connect(self._update)
        self.pins_box.toggled.connect(self._update)
        self._update()

    def _update(self, *_args) -> None:
        # The box rounds what it shows; keep full precision while it still shows the suggestion.
        scale = self.scale_box.value()
        if abs(scale - self.suggested) < 1e-4:
            scale = self.suggested
        turn = self.rotation_box.currentIndex() * 90
        self.art = dxf.to_symbol(self.drawing, scale, turn, self.join_box.isChecked())
        self.preview.art = self.art
        self.preview.show_pins = self.pins_box.isChecked()
        self.preview.update()
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(bool(self.art.graphics))
        self.info.setText("\n".join(self._notes(scale)))

    def pins(self) -> list[tuple[int, int]]:
        return self.art.pins if self.pins_box.isChecked() else []

    def _notes(self, scale: float) -> list[str]:
        w, h = (v * scale for v in self.drawing.size())
        if self.rotation_box.currentIndex() % 2:
            w, h = h, w
        count = len(self.art.graphics)
        notes = [f"{count} shape{'s' * (count != 1)}, {w / GRID:.1f} × {h / GRID:.1f} grid steps. "
                 "A resistor is 6 grid steps long."]
        if self.pins_box.isChecked():
            n = len(self.art.pins)
            notes.append(f"{n} pin{'s' * (n != 1)} found." if n else
                         "No leads found on the grid: add pins with the Pin tool.")
            if self.art.off_grid:
                notes.append(f"{self.art.off_grid} more lead end(s) are off the 10-unit pin grid at this scale.")
        if self.drawing.skipped:
            notes.append("Not imported: " + ", ".join(
                f"{n} × {SKIPPED_NAMES.get(kind, kind)}" for kind, n in sorted(self.drawing.skipped.items())) + ".")
        return notes
