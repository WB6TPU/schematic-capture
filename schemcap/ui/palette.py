"""Symbol palette: simulator mode, categories, search, click to place, drag onto the canvas."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.modes import GENERAL, SymbolMode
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
    modeChosen = Signal(str)  # the user picked another mode (its id)

    def __init__(self, library: SymbolLibrary, parent=None, modes: tuple[SymbolMode, ...] = (GENERAL,)):
        super().__init__(parent)
        self.library = library
        self.mode = modes[0]
        self.mode_box = QComboBox()
        for m in modes:
            self.mode_box.addItem(m.name, m.id)
        self.mode_box.setToolTip("General lists every symbol; the others list only what that simulator can use")
        self.mode_box.activated.connect(lambda _: self.modeChosen.emit(self.mode_box.currentData()))
        mode_label = QLabel("Symbols &for")
        mode_label.setBuddy(self.mode_box)
        self.search = QLineEdit(placeholderText="Search symbols…")
        self.search.setClearButtonEnabled(True)
        self.tree = _Tree()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(32, 32))
        self.tree.setDragEnabled(True)
        self.tree.setDragDropMode(QTreeWidget.DragOnly)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        row = QHBoxLayout()
        row.addWidget(mode_label)
        row.addWidget(self.mode_box, 1)
        lay.addLayout(row)
        lay.addWidget(self.search)
        lay.addWidget(self.tree)
        self.more = QLabel()  # search matches that the mode hides
        self.more.setWordWrap(True)
        self.more.linkActivated.connect(self.modeChosen)
        self.more.hide()
        lay.addWidget(self.more)
        self.search.textChanged.connect(self._filter)
        self.tree.itemClicked.connect(self._clicked)
        self.tree.itemActivated.connect(self._clicked)
        self.rebuild()

    def set_mode(self, mode: SymbolMode) -> None:
        """List the symbols this mode's simulator can use."""
        self.mode = mode
        self.mode_box.setCurrentIndex(self.mode_box.findData(mode.id))
        self._filter()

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
        self._filter()

    def _filter(self, _text: str = "") -> None:
        """Show what matches both the mode and the search text."""
        text = self.search.text().strip().lower()
        elsewhere = 0
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            any_visible = False
            for j in range(top.childCount()):
                child = top.child(j)
                sid = child.data(0, SID_ROLE)
                found = not text or text in child.text(0).lower() or text in sid or text in top.text(0).lower()
                visible = found and self.mode.supports(self.library.get(sid))
                elsewhere += found and not visible
                child.setHidden(not visible)
                any_visible |= visible
            top.setHidden(not any_visible)
        if text and elsewhere:
            self.more.setText(f'{elsewhere} more match{"es" * (elsewhere > 1)} in '
                              f'<a href="{GENERAL.id}">{GENERAL.name}</a>')
        self.more.setVisible(bool(text and elsewhere))

    def _clicked(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        sid = item.data(0, SID_ROLE)
        if sid:
            self.symbolChosen.emit(sid)
