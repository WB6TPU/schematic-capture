"""End-to-end editor tests driving the real Qt widgets (offscreen)."""

import json

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, QPointF, QStandardPaths, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit  # noqa: E402

from schemcap.core.netlist import build_circuit  # noqa: E402
from schemcap.core.writers import get_writer  # noqa: E402
from schemcap.ui.main_window import MainWindow  # noqa: E402
from schemcap.ui.scene import PLACE, SELECT, WIRE  # noqa: E402

QStandardPaths.setTestModeEnabled(True)


@pytest.fixture
def win(qtbot, lib):
    w = MainWindow(lib, offer_recovery=False)
    w._autosave.stop()
    w.resize(1200, 800)
    w.show()
    qtbot.waitExposed(w)
    w.view.resetTransform()
    w.view.scale(2, 2)
    w.view.centerOn(0, 0)
    yield w
    w.doc.mark_saved()
    w.close()
    w.deleteLater()
    qtbot.wait(1)


def _send(win, kind, scene_xy, button=Qt.LeftButton, buttons=None, mods=Qt.NoModifier):
    vp = win.view.viewport()
    local = QPointF(win.view.mapFromScene(QPointF(*scene_xy)))
    glob = QPointF(vp.mapToGlobal(local.toPoint()))
    if buttons is None:
        buttons = Qt.NoButton if kind == QEvent.MouseButtonRelease else button
    ev = QMouseEvent(kind, local, glob, button if kind != QEvent.MouseMove else Qt.NoButton, buttons, mods)
    QApplication.sendEvent(vp, ev)


def click(win, xy, button=Qt.LeftButton, mods=Qt.NoModifier):
    _send(win, QEvent.MouseMove, xy, buttons=Qt.NoButton)
    _send(win, QEvent.MouseButtonPress, xy, button, mods=mods)
    _send(win, QEvent.MouseButtonRelease, xy, button, mods=mods)


def drag(win, a, b):
    _send(win, QEvent.MouseMove, a, buttons=Qt.NoButton)
    _send(win, QEvent.MouseButtonPress, a)
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    _send(win, QEvent.MouseMove, mid, buttons=Qt.LeftButton)
    _send(win, QEvent.MouseMove, b, buttons=Qt.LeftButton)
    _send(win, QEvent.MouseButtonRelease, b)


def comps(win, symbol=None):
    return [c for c in win.doc.schematic.components.values() if symbol is None or c.symbol_id == symbol]


def test_place_parts_from_palette_and_keep_placing(win):
    win.palette.symbolChosen.emit("resistor")
    assert win.scene.mode == PLACE
    click(win, (0, 0))
    click(win, (100, 0))
    assert [c.refdes for c in comps(win)] == ["R1", "R2"]
    assert {(c.x, c.y) for c in comps(win)} == {(0, 0), (100, 0)}
    win.act_escape.trigger()
    assert win.scene.mode == SELECT


def test_place_snaps_and_rotates_ghost(win):
    win.scene.start_place("capacitor")
    win.act_rotate.trigger()
    click(win, (43, 17))
    (c,) = comps(win)
    assert (c.x, c.y, c.rotation) == (40, 20, 90)


def test_build_rc_filter_by_mouse_and_export_spice(win):
    s = win.scene
    s.start_place("vdc")
    click(win, (0, 0))          # V1 pins (0,-40),(0,40)
    s.start_place("resistor")
    win.act_rotate.trigger()
    click(win, (60, -40))       # R1 pins (90,-40),(30,-40)
    s.start_place("capacitor")
    click(win, (120, 0))        # C1 pins (120,-30),(120,30)
    s.start_place("ground")
    click(win, (0, 80))
    click(win, (120, 80))
    win.act_escape.trigger()

    # wires: click a pin end in select mode starts a wire; ending on a pin finishes it
    click(win, (0, -40))
    assert s.mode == WIRE
    click(win, (30, -40))
    click(win, (90, -40))
    click(win, (120, -40))
    click(win, (120, -30))      # ends on C1 pin: wire finished, still in wire mode
    click(win, (0, 40))
    click(win, (0, 80))
    click(win, (120, 30))
    click(win, (120, 80))
    win.act_escape.trigger()

    sch = win.doc.schematic
    circuit = build_circuit(sch, win.library)
    text = get_writer("spice").write(circuit)
    assert "R1 N002 N001 1k" in text
    assert "C1 N002 0 100n" in text
    assert "V1 N001 0 DC 5" in text

    win.act_undo.trigger()  # removes last wire
    assert "C1 N002 N003 100n" in get_writer("spice").write(build_circuit(win.doc.schematic, win.library))
    win.act_redo.trigger()
    assert win.doc.schematic.to_dict() == sch.to_dict()


def test_drag_moves_part_and_stretches_wire(win):
    s = win.scene
    s.start_place("resistor")
    click(win, (0, 0))
    win.act_escape.trigger()
    click(win, (0, 30))
    click(win, (0, 100))
    click(win, (50, 100))
    win.act_escape.trigger()
    win.act_escape.trigger()
    drag(win, (0, 0), (40, 0))
    (r,) = comps(win)
    assert (r.x, r.y) == (40, 0)
    wire_ends = {p for w in win.doc.schematic.wires.values() for p in (w.a, w.b)}
    assert (40, 30) in wire_ends
    win.act_undo.trigger()
    assert (comps(win)[0].x, comps(win)[0].y) == (0, 0)


def test_rubber_band_select_and_delete(win):
    s = win.scene
    s.start_place("resistor")
    for x in (0, 100, 300):
        click(win, (x, 0))
    win.act_escape.trigger()
    drag(win, (-50, -60), (150, 60))
    assert len(s.selected_ids()[0]) == 2
    win.act_delete.trigger()
    assert [c.refdes for c in comps(win)] == ["R3"]


def test_rf_port_numbers_follow_references(win):
    s = win.scene

    def ports():
        return [(c.refdes, c.props["num"]) for c in comps(win)]

    s.start_place("rfport")
    for n in (1, 2):
        assert (s._ghost.comp.refdes, s._ghost.comp.props["num"]) == (f"P{n}", str(n))
        click(win, (150 * (n - 1), 0))
    assert s._ghost.comp.props["num"] == "3"
    win.act_escape.trigger()
    s.select_ids([comps(win)[1].id], [])
    s.duplicate()
    assert ports() == [("P1", "1"), ("P2", "2"), ("P3", "3")]
    win.props._refdes.setText("P7")
    win.props._refdes.editingFinished.emit()
    assert ports()[2] == ("P7", "7")
    assert win.props._fields["num"].text() == "7"
    win.act_undo.trigger()
    assert ports()[2] == ("P3", "3")


def test_property_panel_edits_value_and_refdes(win, qtbot):
    s = win.scene
    s.start_place("resistor")
    click(win, (0, 0))
    win.act_escape.trigger()
    _send(win, QEvent.MouseButtonDblClick, (0, 0))
    panel = win.props
    value = panel._fields["value"]
    assert isinstance(value, QLineEdit) and value.text() == "1k"
    value.setText("4.7k")
    value.editingFinished.emit()
    assert comps(win)[0].props["value"] == "4.7k"
    panel._refdes.setText("RLOAD1")
    panel._refdes.editingFinished.emit()
    assert comps(win)[0].refdes == "RLOAD1"
    win.act_undo.trigger()
    win.act_undo.trigger()
    assert (comps(win)[0].refdes, comps(win)[0].props["value"]) == ("R1", "1k")


def test_property_panel_choice_field(win):
    win.scene.start_place("switch")
    click(win, (0, 0))
    win.act_escape.trigger()
    win.scene.select_ids([comps(win)[0].id])
    box = win.props._fields["state"]
    assert isinstance(box, QComboBox)
    box.setCurrentText("open")
    assert comps(win)[0].props["state"] == "open"


def test_digital_blocks_offer_schemes_and_data_patterns(win):
    for sid, x in (("dig_mod", 0), ("dig_demod", 200)):
        win.scene.start_place(sid)
        click(win, (x, 0))
        win.act_escape.trigger()
    mod, demod = comps(win)
    items = lambda box: [box.itemText(i) for i in range(box.count())]  # noqa: E731

    win.scene.select_ids([mod.id])
    scheme, data = win.props._fields["scheme"], win.props._fields["data"]
    assert scheme.currentText() == "qpsk" and "" not in items(scheme) and "gmsk" in items(scheme)
    assert items(data)[:2] == ["", "prbs7"] and items(data)[-1] == "external"
    scheme.setCurrentText("16qam")
    data.setCurrentText("prbs9")
    assert (mod.props["scheme"], mod.props["data"]) == ("16qam", "prbs9")
    win.act_undo.trigger()
    assert data.currentText() == "" and comps(win)[0].props["data"] == ""

    win.scene.select_ids([demod.id])
    scheme = win.props._fields["scheme"]
    assert scheme.currentText() == "" and "data" in win.props._fields
    scheme.setCurrentText("8psk")
    scheme.setCurrentText("")  # back to "same as modulator"
    assert comps(win)[1].props["scheme"] == ""


def test_choice_field_shows_values_outside_its_list_and_mixed_parts(win):
    for x in (0, 200):
        win.scene.start_place("dig_mod")
        click(win, (x, 0))
        win.act_escape.trigger()
    a, b = (c.id for c in comps(win))
    win.scene.select_ids([a])
    win.doc.edit("typed in another program", lambda s: s.components[a].props.update(scheme="QPSK"))
    box = win.props._fields["scheme"]
    count = box.count()
    assert box.currentText() == "QPSK"
    box.setCurrentText("bpsk")
    assert box.currentText() == "bpsk" and box.count() == count - 1  # the extra entry is gone
    win.scene.select_ids([a, b])
    box = win.props._fields["scheme"]
    assert box.currentIndex() == -1 and box.placeholderText() == "(mixed)"
    box.setCurrentText("bpsk")
    assert [c.props["scheme"] for c in comps(win)] == ["bpsk", "bpsk"]


def test_property_panel_show_checkbox(win):
    win.scene.start_place("bpf")
    click(win, (0, 0))
    win.act_escape.trigger()
    win.scene.select_ids([comps(win)[0].id])
    assert isinstance(win.props._fields["type"], QComboBox)
    order, f0 = win.props._show["order"], win.props._show["f0"]
    assert not order.isChecked() and f0.isChecked()
    order.click()
    f0.click()
    c = comps(win)[0]
    assert c.shown == {"order": True, "f0": False}
    item = win.scene._comp_items[c.id]
    assert "order=3" in item._lines and not any(t.startswith("f0=") for t in item._lines)
    order.click()  # back to the symbol's default: the override goes away
    assert comps(win)[0].shown == {"f0": False}
    for _ in range(3):
        win.act_undo.trigger()
    assert comps(win)[0].shown == {} and win.props._show["f0"].isChecked()


def test_double_click_opens_property_dialog(win, qtbot):
    win.scene.start_place("lpf")
    click(win, (0, 0))
    win.act_escape.trigger()
    _send(win, QEvent.MouseButtonDblClick, (0, 0))
    dlg = win._prop_dialog
    assert dlg is not None and dlg.isVisible()
    f0 = dlg.panel._fields["f0"]
    f0.setText("2.4G")
    f0.editingFinished.emit()
    dlg.panel._show["order"].click()
    c = comps(win)[0]
    assert c.props["f0"] == "2.4G" and c.shown == {"order": True}
    assert win.props._fields["f0"].text() == "2.4G"  # the docked panel follows
    win.act_undo.trigger()
    win.act_undo.trigger()
    win.act_undo.trigger()  # undo the placement: the dialog closes itself
    assert win._prop_dialog is None and not comps(win)


def test_copy_paste_and_annotate(win):
    win.scene.start_place("resistor")
    click(win, (200, 0))
    click(win, (0, 0))
    win.act_escape.trigger()
    win.scene.select_all()
    win.act_copy.trigger()
    win.act_paste.trigger()
    assert sorted(c.refdes for c in comps(win)) == ["R1", "R2", "R3", "R4"]
    win.annotate()
    by_pos = sorted(comps(win), key=lambda c: (c.y, c.x))
    assert [c.refdes for c in by_pos] == ["R1", "R2", "R3", "R4"]


def test_save_open_and_export(win, tmp_path):
    win.scene.start_place("resistor")
    click(win, (0, 0))
    win.act_escape.trigger()
    path = tmp_path / "t.schx"
    assert win._save_to(str(path))
    assert not win.doc.dirty
    assert json.loads(path.read_text())["components"][0]["refdes"] == "R1"
    win.doc.edit("clear", lambda s: s.components.clear())
    win.doc.mark_saved()
    assert win.open_path(str(path))
    assert [c.refdes for c in comps(win)] == ["R1"]
    svg = tmp_path / "t.svg"
    win.render_image(str(svg), "svg")
    assert "<svg" in svg.read_text()
    pdf = tmp_path / "t.pdf"
    win.render_image(str(pdf), "pdf")
    assert pdf.read_bytes().startswith(b"%PDF")
    png = tmp_path / "t.png"
    assert win.render_image(str(png), "png")
    assert png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_png_export_draws_on_white(win, tmp_path):
    from PySide6.QtGui import QImage

    win.scene.start_place("resistor")
    click(win, (0, 0))
    win.act_escape.trigger()
    png = tmp_path / "r.png"
    assert win.render_image(str(png), "png")
    img = QImage(str(png))
    assert not img.isNull()
    assert img.width() >= 100 and img.height() >= 100
    assert img.pixelColor(0, 0).name() == "#ffffff"
    colors = {img.pixelColor(x, y).name() for x in range(0, img.width(), 3) for y in range(0, img.height(), 3)}
    assert len(colors) > 1, "the resistor should be drawn"


def test_checks_panel_lists_problems(win):
    win.scene.start_place("resistor")
    click(win, (0, 0))
    win.act_escape.trigger()
    issues = win.run_checks()
    assert any("No ground" in i.message for i in issues)
    assert win.issues.count() == len(issues)


def test_wire_space_flips_corner(win, qtbot):
    win.act_wire.trigger()
    click(win, (0, 0))
    qtbot.keyClick(win.view.viewport(), Qt.Key_Space)
    click(win, (50, 50))
    win.act_escape.trigger()
    pts = {p for w in win.doc.schematic.wires.values() for p in (w.a, w.b)}
    assert (0, 50) in pts and (50, 0) not in pts


def test_cli_netlist(lib, tmp_path, capsys):
    from schemcap import cli
    from schemcap.core import fileio

    from .circuits import rc_lowpass

    path = tmp_path / "rc.schx"
    fileio.save(rc_lowpass(lib), lib, path)
    assert cli.main([str(path)]) == 0
    assert "R1 OUT IN 1k" in capsys.readouterr().out
    assert cli.main([str(path), "--check"]) == 0
    out = tmp_path / "rc.json"
    assert cli.main([str(path), "-f", "json", "-o", str(out)]) == 0
    assert json.loads(out.read_text())["format"] == "schemcap-circuit"


def test_point_conversion_sanity(win):
    p = win.view.mapFromScene(QPointF(0, 0))
    assert isinstance(p, QPoint)


def test_custom_symbol_reload_keeps_placed_parts(qtbot, tmp_path, monkeypatch):
    from schemcap.core import edits, fileio
    from schemcap.core.symbols import load_builtin_library
    from schemcap.ui import userlib

    monkeypatch.setattr(userlib, "default_symbol_dir", lambda: tmp_path / "symbols")
    monkeypatch.setattr(userlib, "extra_folders", lambda settings: [])
    w = MainWindow(load_builtin_library(), offer_recovery=False)
    w._autosave.stop()
    monkeypatch.setattr("schemcap.ui.main_window.QInputDialog.getItem",
                        lambda *a, **k: (next(x for x in a[3] if "[resistor]" in x), True))
    monkeypatch.setattr("schemcap.ui.main_window.QInputDialog.getText", lambda *a, **k: ("myres", True))
    monkeypatch.setattr(w, "_open_in_editor", lambda path: None)
    path = w.new_symbol_from_copy()
    assert path == tmp_path / "symbols" / "myres.json" and "myres" in w.library
    assert any(s.id == "myres" for s in w.library.categories()["Custom"])

    w.doc.edit("place", lambda s: edits.place_component(s, w.library, "myres", 0, 0))
    before = w.library.get("myres").graphics

    data = json.loads(path.read_text())
    data["graphics"].append({"type": "circle", "center": [0, 0], "r": 3, "fill": True})
    path.write_text(json.dumps(data))
    w.reload_library()

    (comp,) = w.doc.schematic.components.values()
    assert comp.symbol_id.startswith("myres@")
    assert w.library.get(comp.symbol_id).graphics == before       # placed part unchanged
    assert len(w.library.get("myres").graphics) == len(before) + 1  # new parts get the edit
    w.doc.undo()
    w.doc.redo()
    assert next(iter(w.doc.schematic.components.values())).symbol_id == comp.symbol_id

    out = tmp_path / "c.schx"
    fileio.save(w.doc.schematic, w.library, out)
    loaded, _ = fileio.load(out, load_builtin_library([tmp_path / "symbols"]))
    assert next(iter(loaded.components.values())).symbol_id == comp.symbol_id
    w.doc.mark_saved()
    w.close()
    w.deleteLater()


# -- text comments ---------------------------------------------------------------
def notes(win):
    return list(win.doc.schematic.notes.values())


def test_place_edit_move_and_delete_text_comment(win, monkeypatch):
    answers = [("Bias network\nkeep short", 12)]
    monkeypatch.setattr(win, "_ask_note", lambda *a, **k: answers.pop(0))
    win.act_note.trigger()
    assert win.scene.mode == "note" and win.act_note.isChecked()
    click(win, (41, 58))
    (n,) = notes(win)
    assert (n.text, n.size, n.x, n.y) == ("Bias network\nkeep short", 12, 40, 60)
    assert win.scene.mode == SELECT
    assert win.scene.selected_ids() == ([], [], [n.id])
    assert win.props.title.text() == "Text comment"
    item = win.scene.note_item(n.id)
    assert item.text_rect().height() > 2 * 12 * 0.9

    # double-click changes it
    answers.append(("Bias network", 20))
    _send(win, QEvent.MouseButtonDblClick, (45, 65))
    (n,) = notes(win)
    assert (n.text, n.size) == ("Bias network", 20)

    # drag moves it; undo puts it back
    win.scene.clearSelection()
    drag(win, (42, 62), (92, 82))
    (n,) = notes(win)
    assert (n.x, n.y) == (90, 80)
    win.act_undo.trigger()
    assert (notes(win)[0].x, notes(win)[0].y) == (40, 60)

    # copy/paste and delete
    win.scene.select_ids(note_ids=[n.id])
    win.act_copy.trigger()
    win.act_paste.trigger()
    assert len(notes(win)) == 2
    win.act_select_all.trigger()
    win.act_delete.trigger()
    assert not notes(win)


def test_cancelled_text_comment_adds_nothing(win, monkeypatch):
    monkeypatch.setattr(win, "_ask_note", lambda *a, **k: None)
    win.act_note.trigger()
    click(win, (0, 0))
    assert not notes(win) and not win.doc.can_undo
    assert win.scene.mode == SELECT


def test_text_comment_is_exported(win, tmp_path):
    win.scene.place_note("Only text", 0, 0, 10)
    out = tmp_path / "n.svg"
    assert win.render_image(str(out), "svg")
    assert "Only text" in out.read_text(encoding="utf-8")


def test_wire_crossing_style_draws_hops(win, tmp_path):
    from schemcap.core import edits
    from schemcap.ui.items import CROSSING_HOP_HORIZONTAL, CROSSING_HOP_VERTICAL, CROSSING_PLAIN

    def both(s):
        edits.add_wire_path(s, [(0, 0), (100, 0)])
        edits.add_wire_path(s, [(50, -50), (50, 50)])

    win.doc.edit("Wires", both)
    items = win.scene._wire_items.values()
    horiz = next(i for i in items if i.wire.y1 == i.wire.y2)
    vert = next(i for i in items if i.wire.x1 == i.wire.x2)
    try:
        win.crossing_actions[CROSSING_PLAIN].trigger()
        assert horiz.hops == [] and vert.hops == []

        win.crossing_actions[CROSSING_HOP_VERTICAL].trigger()
        assert vert.hops == [(50, 0)] and horiz.hops == []
        r = vert.drawn_path().boundingRect()
        assert r.right() == pytest.approx(50 + vert.HOP_RADIUS)  # bulges to the right
        assert win.settings.value("view/wireCrossings") == CROSSING_HOP_VERTICAL
        assert win.render_image(str(tmp_path / "hop.png"), "png")

        win.crossing_actions[CROSSING_HOP_HORIZONTAL].trigger()
        assert horiz.hops == [(50, 0)] and vert.hops == []
        assert horiz.drawn_path().boundingRect().top() == pytest.approx(-horiz.HOP_RADIUS)  # bulges upwards

        # a wire ending at the crossing joins the wires: the hop goes and a dot is drawn
        win.doc.edit("Join", lambda s: edits.add_wire_path(s, [(50, 0), (50, 30)]))
        assert all(i.hops == [] for i in win.scene._wire_items.values())
    finally:
        win.set_crossing_style(CROSSING_PLAIN)


class _FakeProc:
    def __init__(self):
        self.running = True

    def poll(self):
        return None if self.running else 0


def test_simulate_writes_json_and_starts_the_viewer_once(win, tmp_path, monkeypatch):
    from schemcap.ui import simulate as sim

    started = []
    monkeypatch.setattr(win, "_checks_ok_for_export", lambda: True)
    monkeypatch.setattr(sim, "has_viewer", lambda python: True)
    monkeypatch.setattr(sim, "start_viewer", lambda python, path: started.append((python, path)) or _FakeProc())
    win.scene.start_place("resistor")
    click(win, (0, 0))
    win.act_escape.trigger()
    schx = tmp_path / "rx.schx"
    assert win._save_to(str(schx))

    assert win.simulate()
    out = tmp_path / "rx.json"
    data = json.loads(out.read_text())
    assert data["format"] == "schemcap-circuit" and data["elements"][0]["refdes"] == "R1"
    assert started == [(sim.simulator_python(win.settings), out)]

    assert win.simulate()  # viewer still open: the file is rewritten, the viewer re-runs by itself
    assert len(started) == 1
    win._sim_proc.running = False
    assert win.simulate()  # viewer was closed: start it again
    assert len(started) == 2


def test_simulate_exports_subsystems_and_needs_a_saved_schematic(win, tmp_path, monkeypatch):
    from schemcap.ui import main_window
    from schemcap.ui import simulate as sim

    from .test_subsystems import AMP, chain

    said = []
    monkeypatch.setattr(win, "_checks_ok_for_export", lambda: True)
    monkeypatch.setattr(sim, "has_viewer", lambda python: True)
    monkeypatch.setattr(sim, "start_viewer", lambda python, path: _FakeProc())
    monkeypatch.setattr(main_window.QMessageBox, "warning", lambda *a, **k: said.append(a[2]))
    monkeypatch.setattr(main_window.QMessageBox, "critical", lambda *a, **k: said.append(a[2]))
    win.scene.start_place("subsys")
    click(win, (0, 0))
    win.act_escape.trigger()
    ref = next(iter(win.doc.schematic.components))
    win.doc.edit("set file", lambda s: s.components[ref].props.update(file="strip.schx"))
    assert not win.simulate() and "Save this schematic first" in said[-1]
    assert win._save_to(str(tmp_path / "rx.schx"))
    assert not win.simulate() and "not found" in said[-1]
    chain(win.library, tmp_path / "strip.schx", AMP)
    assert win.simulate()
    assert json.loads((tmp_path / "strip.json").read_text())["elements"][0]["refdes"] == "A1"


def _edit_on_disk(path, change):
    """Rewrite the file the way the simulator's window does."""
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def test_values_saved_by_the_simulator_are_taken_over(win, qtbot, tmp_path):
    win.scene.start_place("resistor")
    click(win, (0, 0))
    click(win, (100, 0))
    win.act_escape.trigger()
    path = tmp_path / "rx.schx"
    assert win._save_to(str(path))
    r1, r2 = win.doc.schematic.components.values()

    def value(comp):
        return win.doc.schematic.components[comp.id].props["value"]

    def set_r1(text):
        return lambda d: next(c for c in d["components"] if c["id"] == r1.id)["props"].update(value=text)

    _edit_on_disk(path, set_r1("2k"))
    qtbot.waitUntil(lambda: value(r1) == "2k", timeout=5000)  # noticed without any action here
    assert not win.doc.dirty and "R1 value = 2k" in win.statusBar().currentMessage()

    win.doc.edit("edit", lambda s: s.components[r2.id].props.update(value="33"))
    _edit_on_disk(path, set_r1("3k"))  # the file was replaced once already: still watched
    qtbot.waitUntil(lambda: value(r1) == "3k", timeout=5000)
    assert value(r2) == "33" and win.doc.dirty  # unsaved work here is kept
    win.doc.undo()
    assert value(r1) == "2k" and value(r2) == "33"

    _edit_on_disk(path, set_r1("4k"))
    assert win.save_file()  # saving at once must not lose the new value
    assert value(r1) == "4k"
    props = {c["refdes"]: c["props"]["value"] for c in json.loads(path.read_text())["components"]}
    assert props == {"R1": "4k", "R2": "33"}


def test_other_changes_on_disk_ask_before_reloading(win, tmp_path, monkeypatch):
    from schemcap.ui import main_window

    win.scene.start_place("resistor")
    click(win, (0, 0))
    win.act_escape.trigger()
    path = tmp_path / "rx.schx"
    assert win._save_to(str(path))
    asked, answer = [], [main_window.QMessageBox.No]
    monkeypatch.setattr(main_window.QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or answer[0])
    _edit_on_disk(path, lambda d: d.update(title="Other"))
    win._check_file_on_disk()
    assert "Reload" in asked[0] and win.doc.schematic.title != "Other"
    win._check_file_on_disk()
    assert len(asked) == 1  # asked once per change
    answer[0] = main_window.QMessageBox.Yes
    _edit_on_disk(path, lambda d: d.update(title="Third"))
    win._check_file_on_disk()
    assert win.doc.schematic.title == "Third"
    path.write_text("{ half a file")
    win._check_file_on_disk()
    assert win.doc.schematic.title == "Third" and len(asked) == 2


def test_simulate_without_rfsim_asks_for_a_python(win, monkeypatch):
    from schemcap.ui import main_window
    from schemcap.ui import simulate as sim

    started, asked = [], []
    monkeypatch.setattr(win, "_checks_ok_for_export", lambda: True)
    monkeypatch.setattr(sim, "has_viewer", lambda python: False)
    monkeypatch.setattr(sim, "start_viewer", lambda python, path: started.append(path))
    monkeypatch.setattr(main_window.QMessageBox, "question",
                        lambda *a, **k: asked.append(a[2]) or main_window.QMessageBox.No)
    assert not win.simulate()
    assert started == [] and "pip install" in asked[0]


def test_simulation_paths_and_command(tmp_path):
    from schemcap.ui import simulate as sim

    assert sim.simulation_path(str(tmp_path / "a.schx"), "/tmp") == tmp_path / "a.json"
    assert sim.simulation_path(None, str(tmp_path)) == tmp_path / "schemcap_simulate" / "untitled.json"
    cmd = sim.viewer_command("/usr/bin/python3", tmp_path / "a.json")
    assert cmd[:3] == ["/usr/bin/python3", "-m", "rfsim.viewer"] and cmd[3].endswith("a.json")


def test_has_viewer_checks_another_python_in_a_subprocess(monkeypatch, tmp_path):
    from schemcap.ui import simulate as sim

    calls = []

    class Done:
        returncode = 0

    monkeypatch.setattr(sim.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or Done())
    other = tmp_path / "venv" / "python"  # a different venv, even if it links to the same base interpreter
    assert sim.has_viewer(str(other))
    assert calls and calls[0][0] == str(other) and "rfsim.viewer" in calls[0][-1]


class _Settings(dict):
    def value(self, key, default=None):
        return self.get(key, default)


def _fake_simulator(path, code=0, mark="RFSIM_SINGLE_FILE = 1\n"):
    path.write_text(f"{mark}import sys\nprint('install numpy', file=sys.stderr)\nsys.exit({code})\n")
    return str(path)


def test_simulator_choice_prefers_chosen_then_installed_then_single_file(monkeypatch, tmp_path):
    import sys

    from schemcap.ui import simulate as sim

    installed = []
    monkeypatch.setattr(sim, "has_viewer", lambda python: bool(installed))
    monkeypatch.setattr(sim, "app_folder", lambda: tmp_path)
    assert sim.simulator_python(_Settings()) == sys.executable
    app = _fake_simulator(tmp_path / "rfsim_app.py")
    assert sim.simulator_python(_Settings()) == app
    installed.append(True)
    assert sim.simulator_python(_Settings()) == sys.executable
    other = _fake_simulator(tmp_path / "other.py")
    assert sim.simulator_python(_Settings({sim.SETTING_PYTHON: other})) == other


def test_single_file_simulator_is_checked_before_use(tmp_path):
    import sys

    from schemcap.ui import simulate as sim

    app = _fake_simulator(tmp_path / "rfsim_app.py")
    assert sim.has_viewer(app)
    assert sim.viewer_command(app, tmp_path / "a.json") == [sys.executable, app, "view",
                                                            str((tmp_path / "a.json").resolve())]
    assert "install numpy" in sim.single_file_problem(_fake_simulator(tmp_path / "b.py", code=1))
    assert "not the RF simulator" in sim.single_file_problem(_fake_simulator(tmp_path / "c.py", mark=""))
    assert not sim.has_viewer(str(tmp_path / "missing.py"))


def test_simulate_shows_what_the_single_file_simulator_lacks(win, monkeypatch, tmp_path):
    from schemcap.ui import main_window
    from schemcap.ui import simulate as sim

    asked = []
    app = _fake_simulator(tmp_path / "rfsim_app.py", code=1)
    monkeypatch.setattr(win, "_checks_ok_for_export", lambda: True)
    monkeypatch.setattr(sim, "simulator_python", lambda settings: app)
    monkeypatch.setattr(main_window.QMessageBox, "question",
                        lambda *a, **k: asked.append(a[2]) or main_window.QMessageBox.No)
    assert not win.simulate()
    assert "install numpy" in asked[0]


def test_about_shows_the_revision_and_its_date(win, monkeypatch):
    import schemcap
    from schemcap.ui import main_window
    shown = []
    monkeypatch.setattr(main_window.QMessageBox, "about", lambda _parent, title, text: shown.append(text))
    help_menu = next(a.menu() for a in win.menuBar().actions() if a.text() == "&Help")
    next(a for a in help_menu.actions() if a.text() == "&About").trigger()
    assert len(shown) == 1
    assert f"Revision {schemcap.__version__}" in shown[0] and schemcap.__date__ in shown[0]


# -- symbol modes -----------------------------------------------------------------
@pytest.fixture
def mode_win(win):
    """A window whose remembered mode is put back afterwards."""
    saved = win.settings.value(win.MODE_KEY)
    win.set_symbol_mode("general")
    yield win
    if saved is None:
        win.settings.remove(win.MODE_KEY)
    else:
        win.settings.setValue(win.MODE_KEY, saved)


def listed(win):
    """Symbol ids and headings shown in the Symbols list."""
    from schemcap.ui.palette import SID_ROLE

    tree, ids, headings = win.palette.tree, set(), set()
    for i in range(tree.topLevelItemCount()):
        top = tree.topLevelItem(i)
        if not top.isHidden():
            headings.add(top.text(0))
            ids |= {top.child(j).data(0, SID_ROLE) for j in range(top.childCount()) if not top.child(j).isHidden()}
    return ids, headings


def test_symbol_mode_filters_the_list_and_is_remembered(mode_win, lib, qtbot):
    win = mode_win
    everything = listed(win)[0]
    assert len(everything) == sum(1 for s in lib if not s.is_kept_copy)
    box = win.palette.mode_box
    box.setCurrentIndex(box.findData("rfsim"))
    box.activated.emit(box.currentIndex())
    ids, headings = listed(win)
    assert "mixer" in ids and "resistor" not in ids and "Passives" not in headings
    win.palette.rebuild()  # as after Reload Symbols
    assert listed(win)[0] == ids

    other = MainWindow(lib, offer_recovery=False)
    qtbot.addWidget(other)
    assert other.symbol_mode.id == "rfsim" and other.palette.mode_box.currentText() == "rfsim"
    other._autosave.stop()
    win.set_symbol_mode("no such mode")
    assert win.symbol_mode.id == "general" and listed(win)[0] == everything


def test_search_points_to_matches_the_mode_hides(mode_win):
    win = mode_win
    win.set_symbol_mode("cktsim")
    win.palette.search.setText("attenuator")
    assert listed(win)[0] == set()
    assert win.palette.more.isVisible() and "2 more matches" in win.palette.more.text()
    win.palette.more.linkActivated.emit("general")
    assert listed(win)[0] == {"attenuator", "sys_attenuator"} and not win.palette.more.isVisible()


def test_checks_and_simulate_follow_the_mode(mode_win, monkeypatch):
    from schemcap.ui import main_window
    from schemcap.ui import simulate as sim

    win = mode_win
    win.set_symbol_mode("rfsim")
    win.act_resistor.trigger()  # shortcuts still place parts the mode does not list
    assert "not supported by rfsim" in win.statusBar().currentMessage()
    click(win, (0, 0))
    win.act_escape.trigger()
    assert len(comps(win, "resistor")) == 1
    assert any("not supported by rfsim" in i.message for i in win.run_checks())

    shown, started = [], []
    monkeypatch.setattr(main_window.QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(sim, "start_viewer", lambda *a: started.append(a))
    win.set_symbol_mode("cktsim")
    assert not any("not supported" in i.message for i in win.run_checks())
    assert not win.simulate()
    assert "open it in cktsim" in shown[0] and started == []


def test_a_simulator_window_can_bring_its_own_modes(qtbot, lib):
    from schemcap.core.modes import GENERAL, SymbolMode

    class Window(MainWindow):
        MODE_KEY = "test/otherSimulatorMode"
        DEFAULT_MODE = "mine"

        def symbol_modes(self):
            return GENERAL, SymbolMode("mine", "Mine", frozenset({"resistor"}))

    w = Window(lib, offer_recovery=False)
    qtbot.addWidget(w)
    w._autosave.stop()
    assert w.symbol_mode.id == "mine" and "resistor" in listed(w)[0] and "npn" not in listed(w)[0]
