"""Symbol editor: core helpers and the editor window driven with real mouse events."""

import json

import pytest

from schemcap.core import symbol_edit as se
from schemcap.core.symbols import SymbolDef, load_builtin_library


# -- core helpers ------------------------------------------------------------------
def test_blank_symbol_needs_pins_and_template_must_match():
    d = se.blank_symbol("x1")
    errors, _ = se.check_symbol(d)
    assert any("at least one pin" in e for e in errors)
    se.add_pin(d, -31, 2)
    se.add_pin(d, 29, -1)
    assert [p["at"] for p in d["pins"]] == [[-30, 0], [30, 0]]
    assert se.add_pin(d, 30, 0) is None  # already a pin there
    d["graphics"].append({"type": "line", "points": [[-30, 0], [30, 0]]})
    d["netlist"]["spice"] = "{refdes} {n1} {n3} {value}"
    errors, _ = se.check_symbol(d)
    assert any("no pin 3" in e for e in errors) and any("no property 'value'" in e for e in errors)
    d["netlist"]["spice"] = "{refdes} {n1} {n2} {value}"
    d["props"].append({"key": "value", "label": "Value", "default": "1k"})
    assert se.check_symbol(d) == ([], [])
    assert se.preview_spice(d) == "X1 N1 N2 1k"
    SymbolDef.from_dict(d)


def test_bad_ids_and_duplicate_keys():
    d = se.blank_symbol("has space")
    se.add_pin(d, 0, 0)
    d["props"] = [{"key": "a"}, {"key": "a"}]
    errors, _ = se.check_symbol(d)
    assert any("id must be" in e for e in errors) and any("same key" in e for e in errors)


def test_handles_reshape_each_shape():
    rect = {"type": "rect", "at": [0, 0], "size": [20, 10]}
    se.move_handle(rect, 2, 30, 40)            # bottom-right corner
    assert rect["at"] == [0, 0] and rect["size"] == [30, 40]
    se.move_handle(rect, 0, 40, 50)            # top-left dragged past the opposite corner
    assert rect["at"] == [30, 40] and rect["size"] == [10, 10]
    circ = {"type": "circle", "center": [0, 0], "r": 5}
    se.move_handle(circ, 0, 0, 12)
    assert circ["r"] == 12
    line = {"type": "line", "points": [[0, 0], [10, 0]]}
    se.move_handle(line, 1, 10, 10)
    assert line["points"][1] == [10, 10]
    arc = {"type": "arc", "center": [0, 0], "r": 10, "start": 0, "span": 90}
    (sx, sy), (ex, ey) = se.arc_endpoints(arc)
    assert (round(sx), round(sy), round(ex), round(ey)) == (10, 0, 0, -10)  # 90° ccw is up on screen
    se.move_handle(arc, 1, -10, 0)
    assert arc["span"] == 180


def test_renumber_updates_template():
    d = {"pins": [{"number": 7, "name": "a", "at": [0, 0]}, {"number": 2, "name": "b", "at": [10, 0]}],
         "netlist": {"spice": "R{refdes} {n7} {n2} 1k"}}
    se.renumber_pins(d)
    assert [p["number"] for p in d["pins"]] == [1, 2] and d["netlist"]["spice"] == "R{refdes} {n1} {n2} 1k"


def test_every_builtin_symbol_passes_the_editor_checks():
    lib = load_builtin_library()
    for sym in lib:
        errors, _ = se.check_symbol(sym.to_dict())
        assert errors == [], (sym.id, errors)


# -- the editor window ------------------------------------------------------------------
pytest.importorskip("PySide6")
from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402


@pytest.fixture
def editor(qtbot, tmp_path):
    from schemcap.ui.symbol_editor import SymbolEditor

    ed = SymbolEditor(se.blank_symbol("myamp"), folder=tmp_path, existing_ids={"resistor"}, categories=["Other"])
    ed.resize(1200, 800)
    ed.show()
    qtbot.waitExposed(ed)
    ed.canvas.resetTransform()
    ed.canvas.scale(5, 5)
    ed.canvas.centerOn(0, 0)
    yield ed
    ed._undo.clear()  # nothing to confirm on close
    ed.close()
    ed.deleteLater()


def _pt(ed, x, y):
    return ed.canvas.mapFromScene(QPointF(x, y))


def click(ed, x, y):
    QTest.mouseClick(ed.canvas.viewport(), Qt.LeftButton, Qt.NoModifier, _pt(ed, x, y))


def dclick(ed, x, y):
    QTest.mouseDClick(ed.canvas.viewport(), Qt.LeftButton, Qt.NoModifier, _pt(ed, x, y))


def drag(ed, a, b):
    vp = ed.canvas.viewport()
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, _pt(ed, *a))
    QTest.mouseMove(vp, _pt(ed, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
    QTest.mouseMove(vp, _pt(ed, *b))
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, _pt(ed, *b))


def test_draw_pins_move_undo_and_save(editor, tmp_path, monkeypatch):
    ed = editor
    ed.set_tool("poly")
    for x, y in [(-20, -20), (-20, 20)]:
        click(ed, x, y)
    dclick(ed, 20, 0)
    ed.set_tool("line")
    click(ed, -40, -10)
    dclick(ed, -20, -10)
    ed.set_tool("line")
    click(ed, -40, 10)
    dclick(ed, -20, 10)
    ed.set_tool("line")
    click(ed, 20, 0)
    dclick(ed, 40, 0)
    ed.set_tool("rect")
    drag(ed, (25, -30), (35, -20))
    ed.set_tool("circle")
    drag(ed, (0, -30), (5, -30))
    ed.set_tool("arc")
    for x, y in [(0, 30), (5, 30), (-5, 30)]:
        click(ed, x, y)
    monkeypatch.setattr("schemcap.ui.symbol_editor.QInputDialog.getText", lambda *a, **k: ("+", True))
    ed.set_tool("text")
    click(ed, -14, 10)
    ed.set_tool("pin")
    for x, y in [(-41, -9), (-40, 10), (40, 0), (40, 0)]:
        click(ed, x, y)
    types = [g["type"] for g in ed.data["graphics"]]
    assert types == ["poly", "line", "line", "line", "rect", "circle", "arc", "text"]
    assert ed.data["graphics"][4] == {"type": "rect", "at": [25, -30], "size": [10, 10], "fill": False}
    assert ed.data["graphics"][6]["start"] == 0 and ed.data["graphics"][6]["span"] == 180
    assert [p["at"] for p in ed.data["pins"]] == [[-40, -10], [-40, 10], [40, 0]]
    assert ed.pin_table.rowCount() == 3

    # select the circle, move it, undo and redo
    ed.set_tool("select")
    drag(ed, (5, -30), (5, -40))
    assert ed.data["graphics"][5]["center"] == [0, -40]
    ed.undo()
    assert ed.data["graphics"][5]["center"] == [0, -30]
    ed.redo()
    assert ed.data["graphics"][5]["center"] == [0, -40]

    # reshape the rectangle by its bottom-right handle
    click(ed, 25, -25)
    drag(ed, (35, -20), (45, -10))
    assert ed.data["graphics"][4]["size"] == [20, 20]

    # delete the circle and the rectangle
    click(ed, 5, -40)
    QTest.mouseClick(ed.canvas.viewport(), Qt.LeftButton, Qt.ShiftModifier, _pt(ed, 25, -25))
    QTest.keyClick(ed.canvas.viewport(), Qt.Key_Delete)
    assert [g["type"] for g in ed.data["graphics"]] == ["poly", "line", "line", "line", "arc", "text"]

    # properties and template
    ed.f_prefix.setText("U")
    ed.f_prefix.editingFinished.emit()
    ed._add_prop()
    ed.prop_table.item(0, 0).setText("gain")
    ed.prop_table.item(0, 2).setText("100")
    ed.f_spice.setPlainText("E{refdes} {n3} 0 {n2} {n1} {gain}")
    assert ed.check() == ([], [])
    assert ed.spice_preview.toPlainText() == "EU1 N3 0 N2 N1 100"
    assert ed.save()
    saved = json.loads((tmp_path / "myamp.json").read_text())
    sym = SymbolDef.from_dict(saved)
    assert sym.ref_prefix == "U" and [p.key for p in sym.props] == ["gain"] and len(sym.pins) == 3


def test_existing_id_cannot_be_saved(editor):
    se.add_pin(editor.data, 0, 0)
    editor.f_id.setText("resistor")
    editor.f_id.editingFinished.emit()
    errors, _ = editor.check()
    assert any("already exists" in e for e in errors)
    assert not editor.save_button.isEnabled()


def test_edit_builtin_from_main_window_keeps_placed_parts(qtbot, tmp_path, monkeypatch):
    from schemcap.core import edits
    from schemcap.ui import userlib
    from schemcap.ui.main_window import MainWindow
    from schemcap.ui.symbol_editor import SymbolEditor

    monkeypatch.setattr(userlib, "default_symbol_dir", lambda: tmp_path / "symbols")
    monkeypatch.setattr(userlib, "extra_folders", lambda settings: [])
    w = MainWindow(load_builtin_library(), offer_recovery=False)
    w._autosave.stop()
    qtbot.addWidget(w)
    monkeypatch.setattr("schemcap.ui.main_window.QInputDialog.getItem",
                        lambda *a, **k: (next(x for x in a[3] if "[resistor]" in x), True))

    def run_editor(editor: SymbolEditor):
        assert editor.data["id"] == "resistor_custom" and editor.data["category"] == "Custom"
        editor.data["graphics"].append({"type": "circle", "center": [0, 0], "r": 3})
        assert editor.save()
        return SymbolEditor.exec  # unused

    monkeypatch.setattr(SymbolEditor, "exec", lambda self: (run_editor(self), 1)[1])
    path = w.edit_symbol()
    assert path == tmp_path / "symbols" / "resistor_custom.json"
    assert "resistor_custom" in w.library and "resistor" in w.library  # built-in untouched

    # edit the user's symbol again while a placed copy exists: the placed copy keeps its drawing
    w.doc.edit("place", lambda s: edits.place_component(s, w.library, "resistor_custom", 0, 0))
    before = w.library.get("resistor_custom").graphics
    monkeypatch.setattr("schemcap.ui.main_window.QInputDialog.getItem",
                        lambda *a, **k: (next(x for x in a[3] if "[resistor_custom]" in x), True))

    def run_again(editor: SymbolEditor):
        assert editor.data["id"] == "resistor_custom"
        editor.data["graphics"].pop()
        assert editor.save()

    monkeypatch.setattr(SymbolEditor, "exec", lambda self: (run_again(self), 1)[1])
    w.edit_symbol()
    (comp,) = w.doc.schematic.components.values()
    assert comp.symbol_id.startswith("resistor_custom@")
    assert w.library.get(comp.symbol_id).graphics == before
    assert len(w.library.get("resistor_custom").graphics) == len(before) - 1
    w.doc.mark_saved()


def test_simulate_as_field_sets_the_part_type(editor):
    editor.f_type.setText("resistor")
    editor.f_type.textEdited.emit("resistor")
    assert editor.data["netlist"]["type"] == "resistor"
    editor.undo()
    assert "type" not in editor.data["netlist"] and editor.f_type.text() == ""
    editor.redo()
    editor.f_type.textEdited.emit("")
    assert "type" not in editor.data["netlist"]
