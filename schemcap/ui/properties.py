"""Property panel: reference designator, value and element parameters."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from ..core import edits
from ..core.document import Document
from ..core.refdes import duplicate_refdes
from ..core.values import is_valid_value

BAD = "QLineEdit { background: #ffd9d6; }"


class PropertyPanel(QWidget):
    def __init__(self, doc: Document, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.comp_ids: list[str] = []
        self._fields: dict[str, QWidget] = {}
        self._refdes: QLineEdit | None = None
        self._building = False

        self.title = QLabel("Nothing selected")
        self.title.setWordWrap(True)
        f = self.title.font()
        f.setBold(True)
        self.title.setFont(f)
        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: #666;")
        self.form_host = QWidget()
        self.form = QFormLayout(self.form_host)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.form_host)
        scroll.setFrameShape(QScrollArea.NoFrame)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(self.title)
        lay.addWidget(self.hint)
        lay.addWidget(scroll, 1)
        doc.subscribe(self._doc_changed)

    # -- selection --------------------------------------------------------------------
    def show_components(self, comp_ids: list[str]) -> None:
        sch = self.doc.schematic
        comp_ids = [c for c in comp_ids if c in sch.components]
        if comp_ids == self.comp_ids and self._fields:
            self._refresh_values()
            return
        self.comp_ids = comp_ids
        self._rebuild()

    def focus_first_field(self) -> None:
        target = self._fields.get("value") or self._refdes or next(iter(self._fields.values()), None)
        if target is not None:
            target.setFocus()
            if isinstance(target, QLineEdit):
                target.selectAll()

    def _clear_form(self) -> None:
        while self.form.rowCount():
            self.form.removeRow(0)
        self._fields = {}
        self._refdes = None

    def _rebuild(self) -> None:
        self._building = True
        self._clear_form()
        sch = self.doc.schematic
        comps = [sch.components[c] for c in self.comp_ids]
        if not comps:
            self.title.setText("Nothing selected")
            self.hint.setText("Select a part to edit it. Double-click a part to jump here.")
            self._building = False
            return
        symbol_ids = {c.symbol_id for c in comps}
        if len(symbol_ids) > 1:
            self.title.setText(f"{len(comps)} parts selected")
            self.hint.setText("Select parts of one type to edit them together.")
            self._building = False
            return
        sym = self.doc.library.get(comps[0].symbol_id)
        if len(comps) == 1:
            self.title.setText(f"{comps[0].refdes or sym.name}  ·  {sym.name}")
        else:
            self.title.setText(f"{len(comps)} × {sym.name}")
        self.hint.setText(sym.description)
        if sym.is_element:
            self._refdes = QLineEdit()
            self._refdes.setEnabled(len(comps) == 1)
            self._refdes.editingFinished.connect(self._apply_refdes)
            self.form.addRow("Reference", self._refdes)
        for p in sym.props:
            label = p.label + (f" ({p.unit})" if p.unit else "")
            if p.choices:
                w = QComboBox()
                w.addItems(list(p.choices))
                w.currentTextChanged.connect(lambda text, key=p.key: self._apply(key, text))
            else:
                w = QLineEdit()
                w.setPlaceholderText(p.default)
                w.editingFinished.connect(lambda key=p.key, le=w: self._apply(key, le.text()))
                if p.numeric:
                    w.textChanged.connect(lambda text, le=w: self._validate(le, text))
                    w.setToolTip("Engineering notation: 4.7k, 100n, 2.2Meg, 1u")
            self._fields[p.key] = w
            self.form.addRow(label, w)
        self._building = False
        self._refresh_values()

    def _refresh_values(self) -> None:
        sch = self.doc.schematic
        comps = [sch.components[c] for c in self.comp_ids if c in sch.components]
        if not comps:
            return
        self._building = True
        sym = self.doc.library.get(comps[0].symbol_id)
        if self._refdes is not None and not self._refdes.hasFocus():
            self._refdes.setText(comps[0].refdes if len(comps) == 1 else "")
            dup = comps[0].refdes in duplicate_refdes(sch) if len(comps) == 1 else False
            self._refdes.setStyleSheet(BAD if dup else "")
            self._refdes.setToolTip("Used by another part" if dup else "")
        for p in sym.props:
            w = self._fields.get(p.key)
            if w is None or w.hasFocus():
                continue
            values = {c.props.get(p.key, p.default) for c in comps}
            text = values.pop() if len(values) == 1 else ""
            if isinstance(w, QComboBox):
                w.setCurrentText(text)
            else:
                w.setText(text)
                if len(values) > 0:
                    w.setPlaceholderText("(mixed)")
        self._building = False

    def _validate(self, le: QLineEdit, text: str) -> None:
        le.setStyleSheet("" if not text.strip() or is_valid_value(text) else BAD)

    def _doc_changed(self) -> None:
        sch = self.doc.schematic
        alive = [c for c in self.comp_ids if c in sch.components]
        if alive != self.comp_ids:
            self.comp_ids = alive
            self._rebuild()
        else:
            self._refresh_values()

    # -- applying edits ---------------------------------------------------------------
    def _apply(self, key: str, value: str) -> None:
        if self._building or not self.comp_ids:
            return
        sch = self.doc.schematic
        ids = [c for c in self.comp_ids if c in sch.components and sch.components[c].props.get(key) != value]
        if not ids:
            return
        name = sch.components[ids[0]].refdes or "part"
        self.doc.edit(f"Edit {name} {key}", lambda s: [edits.set_properties(s, i, props={key: value}) for i in ids])

    def _apply_refdes(self) -> None:
        if self._building or len(self.comp_ids) != 1 or self._refdes is None:
            return
        cid = self.comp_ids[0]
        new = self._refdes.text().strip()
        if new and new != self.doc.schematic.components[cid].refdes:
            self.doc.edit(f"Rename to {new}", lambda s: edits.set_properties(s, cid, refdes=new))
            self._rebuild()
