"""Symbol palette: categories, search, click to place, drag onto the canvas."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QSize, Qt, Signal
from PySide6.QtWidgets import QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from ..core.symbols import SymbolLibrary
from .render import symbol_icon
from .view import SYMBOL_MIME

SID_ROLE = Qt.UserRole + 1


class _Tree(QTreeWidget):
    def mimeData(self, items) -> QMimeData:
        mime = QMimeData()
        sid = items[0].data(0, SID_ROLE) if items else None
        if sid:
            mime.setData(SYMBOL_MIME, sid.encode())
        return mime

    def mimeTypes(self):
        return [SYMBOL_MIME]


class SymbolPalette(QWidget):
    symbolChosen = Signal(str)

    def __init__(self, library: SymbolLibrary, parent=None):
        super().__init__(parent)
        self.library = library
        self.search = QLineEdit(placeholderText="Search symbols…")
        self.search.setClearButtonEnabled(True)
        self.tree = _Tree()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(32, 32))
        self.tree.setDragEnabled(True)
        self.tree.setDragDropMode(QTreeWidget.DragOnly)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.search)
        lay.addWidget(self.tree)
        self.search.textChanged.connect(self._filter)
        self.tree.itemClicked.connect(self._clicked)
        self.tree.itemActivated.connect(self._clicked)
        self.rebuild()

    def rebuild(self) -> None:
        self.tree.clear()
        for category, syms in self.library.categories().items():
            top = QTreeWidgetItem([category])
            top.setFlags(Qt.ItemIsEnabled)
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            self.tree.addTopLevelItem(top)
            for s in syms:
                it = QTreeWidgetItem([s.name])
                it.setIcon(0, symbol_icon(s))
                it.setData(0, SID_ROLE, s.id)
                tip = s.description or s.name
                if not s.netlist.get("spice") and s.is_element:
                    tip += "\n(no SPICE line: exported to the JSON circuit only)"
                it.setToolTip(0, tip)
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
                top.addChild(it)
            top.setExpanded(True)

    def _filter(self, text: str) -> None:
        text = text.strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            any_visible = False
            for j in range(top.childCount()):
                child = top.child(j)
                sid = child.data(0, SID_ROLE)
                visible = not text or text in child.text(0).lower() or text in sid or text in top.text(0).lower()
                child.setHidden(not visible)
                any_visible |= visible
            top.setHidden(not any_visible)

    def _clicked(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        sid = item.data(0, SID_ROLE)
        if sid:
            self.symbolChosen.emit(sid)
