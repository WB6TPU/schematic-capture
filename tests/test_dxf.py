"""DXF import: the reader, the conversion to symbol graphics, and the symbol editor's import command."""

import json
import math
from pathlib import Path

import pytest

from schemcap.core import dxf
from schemcap.core import symbol_edit as se
from schemcap.core.symbols import SymbolDef

DATA = Path(__file__).parent / "data"


def tags(*pairs):
    return "".join(f"{code}\n{value}\n" for code, value in pairs)


def drawing(entities, blocks="", tables="", units=0):
    text = (tags((0, "SECTION"), (2, "HEADER"), (9, "$INSUNITS"), (70, units), (0, "ENDSEC"))
            + tags((0, "SECTION"), (2, "TABLES")) + tables + tags((0, "ENDSEC"))
            + tags((0, "SECTION"), (2, "BLOCKS")) + blocks + tags((0, "ENDSEC"))
            + tags((0, "SECTION"), (2, "ENTITIES")) + entities + tags((0, "ENDSEC"), (0, "EOF")))
    return dxf.read_dxf(text.encode())


def line(x0, y0, x1, y1, *extra):
    return tags((0, "LINE"), *extra, (10, x0), (20, y0), (11, x1), (21, y1))


def near(a, b):
    return a == pytest.approx(b, abs=1e-6)


# -- the two sample symbols (trimmed AutoCAD exports) ---------------------------------
def test_if_transformer_sample():
    art = dxf.to_symbol(dxf.read_dxf((DATA / "if_transformer.dxf").read_bytes()))
    assert art.scale == 100 and art.off_grid == 0
    assert art.pins == [(-10, -20), (-10, 20), (10, -20), (10, 20)]
    assert sorted(g["type"] for g in art.graphics) == ["arc"] * 8 + ["line", "poly"]
    ends = [p for g in art.graphics if g["type"] == "arc" for p in se.arc_endpoints(g)]
    for pin in art.pins:
        assert min(math.dist(pin, p) for p in ends) < 0.05
    arrow = next(g for g in art.graphics if g["type"] == "poly")
    assert [22.5, -15] in arrow["points"]      # it points up and to the right, as drawn


def test_variable_capacitor_sample():
    art = dxf.to_symbol(dxf.read_dxf((DATA / "variable_capacitor.dxf").read_bytes()))
    assert art.pins == [(-20, 0), (20, 0)]     # not the plates or the arrow's tail
    assert sorted(g["type"] for g in art.graphics) == ["arc", "line", "line", "line", "line", "poly"]
    turned = dxf.to_symbol(dxf.read_dxf((DATA / "variable_capacitor.dxf").read_bytes()), rotation=90)
    assert turned.pins == [(0, -20), (0, 20)]


# -- entities -------------------------------------------------------------------------
def test_polyline_bulge_and_mirrored_arc():
    d = drawing(tags((0, "LWPOLYLINE"), (90, 3), (70, 0), (10, 0), (20, 0), (10, 10), (20, 0), (42, 1), (10, 10), (20, 10)))
    straight, arc = d.shapes
    assert straight["points"] == [(0, 0), (10, 0)]
    assert near(arc["center"], (10, 5)) and near(arc["r"], 5) and near(arc["span"], 180)
    assert near(arc["start"], 270)             # counter-clockwise from the lower point: bulges right
    d = drawing(tags((0, "ARC"), (10, 5), (20, 0), (40, 2), (50, 0), (51, 90), (230, -1)))
    assert near(d.shapes[0]["center"], (-5, 0)) and near(d.shapes[0]["start"], 90) and near(d.shapes[0]["span"], 90)


def test_ellipse_and_spline_become_polylines():
    d = drawing(tags((0, "ELLIPSE"), (10, 0), (20, 0), (11, 10), (21, 0), (40, 0.5), (41, 0), (42, math.tau)))
    (e,) = d.shapes
    assert e["type"] == "poly" and all(near((x / 10) ** 2 + (y / 5) ** 2, 1) for x, y in e["points"])
    d = drawing(tags((0, "ELLIPSE"), (10, 1), (20, 2), (11, 0), (21, 3), (40, 1), (41, 0), (42, math.tau)))
    assert d.shapes[0]["type"] == "circle" and near(d.shapes[0]["r"], 3)
    bezier = tags((0, "SPLINE"), (70, 8), (71, 3), *((40, k) for k in (0, 0, 0, 0, 1, 1, 1, 1)),
                  (10, 0), (20, 0), (10, 0), (20, 10), (10, 10), (20, 10), (10, 10), (20, 0))
    pts = drawing(bezier).shapes[0]["points"]
    assert near(pts[0], (0, 0)) and near(pts[-1], (10, 0)) and near(pts[len(pts) // 2], (5, 7.5))


def test_old_polyline_solid_and_hatch():
    vertex = [tags((0, "VERTEX"), (10, x), (20, y)) for x, y in [(0, 0), (4, 0), (4, 4)]]
    d = drawing(tags((0, "POLYLINE"), (66, 1), (70, 1)) + "".join(vertex) + tags((0, "SEQEND"))
                + tags((0, "SOLID"), (10, 0), (20, 0), (11, 2), (21, 0), (12, 0), (22, 2), (13, 2), (23, 2))
                + tags((0, "HATCH"), (10, 0), (20, 0), (2, "SOLID"), (70, 1), (91, 1), (92, 2), (72, 0), (73, 1), (93, 3),
                       (10, 5), (20, 5), (10, 9), (20, 5), (10, 5), (20, 9), (97, 0)))
    tri, square, hatch = d.shapes
    assert tri == {"type": "poly", "points": [(0, 0), (4, 0), (4, 4)]}
    assert square["fill"] and square["points"] == [(0, 0), (2, 0), (2, 2), (0, 2)]
    assert hatch["fill"] and hatch["points"] == [(5, 5), (9, 5), (5, 9)]


def test_nested_blocks_with_scale_rotation_and_array():
    blocks = (tags((0, "BLOCK"), (2, "Inner"), (10, 1), (20, 0)) + line(1, 0, 2, 0) + tags((0, "ENDBLK"))
              + tags((0, "BLOCK"), (2, "OUTER"), (10, 0), (20, 0))
              + tags((0, "INSERT"), (2, "INNER"), (10, 0), (20, 0), (50, 90)) + tags((0, "ENDBLK")))
    d = drawing(tags((0, "INSERT"), (2, "outer"), (10, 5), (20, 5), (41, 3), (42, 2), (70, 2), (44, 10)), blocks)
    assert [[tuple(round(v, 6) for v in p) for p in g["points"]] for g in d.shapes] == [[(5, 5), (5, 7)], [(15, 5), (15, 7)]]
    loop = tags((0, "BLOCK"), (2, "A"), (10, 0), (20, 0)) + line(0, 0, 1, 0) + tags((0, "INSERT"), (2, "A"), (0, "ENDBLK"))
    assert drawing(tags((0, "INSERT"), (2, "A")), loop).skipped["INSERT"] == 1   # a block inside itself ends


def test_text():
    d = drawing(tags((0, "TEXT"), (10, 0), (20, 0), (40, 7.2), (1, "10%%p5 \\U+03A9"))
                + tags((0, "MTEXT"), (10, 0), (20, 50), (40, 7.2), (71, 5), (1, "{\\fArial|b0;A\\H2x;B}\\Pcd")))
    texts = [dxf._symbol_graphic(g) for g in d.shapes]
    assert [t["text"] for t in texts] == ["10±5 Ω", "AB", "cd"]
    assert texts[0]["at"] == [0, -3.6] and texts[0]["size"] == 10 and texts[0]["anchor"] == "l"
    assert near((texts[1]["at"][1] + texts[2]["at"][1]) / 2, -50) and texts[1]["at"][1] < texts[2]["at"][1]


def test_hidden_things_are_left_out_and_unsupported_ones_counted():
    layers = tags((0, "TABLE"), (2, "LAYER"), (0, "LAYER"), (2, "Off"), (62, -7), (70, 0), (0, "ENDTAB"))
    d = drawing(line(0, 0, 9, 0) + line(0, 0, 9, 9, (8, "OFF")) + line(0, 0, 9, 9, (67, 1)) + line(0, 0, 9, 9, (60, 1))
                + tags((0, "DIMENSION"), (10, 0), (20, 0)), tables=layers)
    assert len(d.shapes) == 1 and d.skipped == {"DIMENSION": 1}


@pytest.mark.parametrize("data, message", [
    (b"AutoCAD Binary DXF\r\n\x1a\x00", "binary"), (b"AC1027\x00\x00", "DWG"), (b"hello\nworld\n", "not a valid DXF"),
    (b"", "no ENTITIES"), (b"0\nSECTION\n2\nENTITIES\n0\nLINE\n10\nnan\n0\nENDSEC\n", "bad number")])
def test_bad_files_give_a_clear_error(data, message):
    with pytest.raises(dxf.DxfError, match=message):
        dxf.read_dxf(data)


def test_too_many_shapes():
    with pytest.raises(dxf.DxfError, match="more than"):
        drawing(line(0, 0, 1, 0) * (dxf.MAX_SHAPES + 1))


# -- scale, joining and pins ------------------------------------------------------------
def test_scale_follows_the_pin_grid():
    # A two-lead box on a 2.54 mm grid, with the units right, unset, and wrongly set to inches.
    box = tags((0, "LWPOLYLINE"), (90, 4), (70, 1), *(p for x, y in [(2.54, -1), (7.62, -1), (7.62, 1), (2.54, 1)]
                                                    for p in ((10, x), (20, y))))
    for units in (4, 0, 1):
        art = dxf.to_symbol(drawing(line(0, 0, 2.54, 0) + box + line(7.62, 0, 10.16, 0), units=units))
        assert art.scale == pytest.approx(10 / 2.54) and art.pins == [(-20, 0), (20, 0)]
    assert dxf.suggest_scale(drawing(line(0, 0, 1e6, 0))) == pytest.approx(60 / 1e6)


def test_lead_off_the_grid_gets_no_pin():
    d = drawing(line(0, 0, 10, 0) + line(10, -10, 10, 10) + line(10, 0, 33, 0))
    art = dxf.to_symbol(d, scale=1)
    assert len(art.pins) == 1 and art.off_grid == 1


def test_join_lines():
    square = [((0, 0), (5, 0)), ((5, 5), (5, 0)), ((5, 5), (0, 5)), ((0, 0), (0, 5))]
    shapes = [{"type": "line", "points": list(p)} for p in square]
    (g,) = dxf.join_lines(shapes)
    assert g["type"] == "poly" and set(g["points"]) == {(0, 0), (5, 0), (5, 5), (0, 5)} and len(g["points"]) == 4
    (g,) = dxf.join_lines([shapes[2], shapes[0], shapes[1]])       # started from the end, then the middle
    assert g["type"] == "line" and g["points"] in ([(0, 0), (5, 0), (5, 5), (0, 5)], [(0, 5), (5, 5), (5, 0), (0, 0)])
    tee = [{"type": "line", "points": [(0, 0), p]} for p in [(5, 0), (-5, 0), (0, 5)]]
    assert dxf.join_lines(tee) == tee


def test_arc_bounds_cover_only_the_arc():
    x0, y0, x1, y1 = se.bounds({"type": "arc", "center": [0, 0], "r": 10, "start": 45, "span": 90})
    s = 10 * math.sqrt(0.5)
    assert near((x0, y0, x1, y1), (-s, -10, s, -s))
    assert near(se.bounds({"type": "arc", "center": [0, 0], "r": 10, "start": 10, "span": -20}),
                (10 * math.cos(math.radians(10)), -10 * math.sin(math.radians(10)), 10, 10 * math.sin(math.radians(10))))


# -- the editor -------------------------------------------------------------------------
@pytest.fixture
def editor(qtbot, tmp_path):
    from schemcap.ui.symbol_editor import SymbolEditor

    ed = SymbolEditor(se.blank_symbol("new_symbol1"), folder=tmp_path, existing_ids={"if_transformer"}, categories=[])
    qtbot.addWidget(ed)
    yield ed
    ed._undo.clear()   # nothing to confirm on close


def test_import_edit_save_and_undo(editor, tmp_path, monkeypatch):
    from schemcap.ui.dxf_import import DxfImportDialog

    ed = editor
    monkeypatch.setattr(DxfImportDialog, "exec", lambda self: 1)
    monkeypatch.setattr("schemcap.ui.symbol_editor.QFileDialog.getOpenFileName",
                        lambda *a, **k: (str(DATA / "if_transformer.dxf"), ""))
    ed.import_button.click()
    assert ed.data["id"] == "if_transformer_2" and ed.data["name"] == "if_transformer"
    assert len(ed.data["graphics"]) == 10 and len(ed.data["pins"]) == 4
    assert len(ed.canvas.selection) == 14
    ed.undo()                                  # one step takes it all back
    assert ed.data["graphics"] == [] and ed.data["pins"] == [] and ed.data["id"] == "new_symbol1"
    ed.redo()
    ed.canvas.selection = {("g", next(i for i, g in enumerate(ed.data["graphics"]) if g["type"] == "poly"))}
    ed.fill_box.setChecked(True)               # imported shapes edit like any other
    ed.f_spice.setPlainText("L{refdes}a {n1} {n2} 1m\nL{refdes}b {n3} {n4} 1m")
    assert ed.check() == ([], []) and ed.save()
    saved = SymbolDef.from_dict(json.loads((tmp_path / "if_transformer_2.json").read_text()))
    assert len(saved.pins) == 4 and any(g.get("fill") for g in saved.graphics)


def test_import_adds_to_an_existing_drawing(editor, monkeypatch):
    from schemcap.ui.dxf_import import DxfImportDialog

    editor.data.update(name="Mine", graphics=[{"type": "circle", "center": [0, 0], "r": 3}])
    se.add_pin(editor.data, 20, 0)

    def choose(dlg):
        dlg.rotation_box.setCurrentIndex(1)
        dlg.pins_box.setChecked(False)
        return 1

    monkeypatch.setattr(DxfImportDialog, "exec", choose)
    assert editor.import_dxf(DATA / "variable_capacitor.dxf")
    assert editor.data["name"] == "Mine" and len(editor.data["pins"]) == 1 and len(editor.data["graphics"]) == 7


def test_import_of_a_bad_file_changes_nothing(editor, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr("schemcap.ui.symbol_editor.QMessageBox.warning", lambda *a: shown.append(a[2]))
    bad = tmp_path / "bad.dxf"
    bad.write_bytes(b"AC1027 dwg")
    assert not editor.import_dxf(bad)
    assert "DWG" in shown[0] and editor.data["graphics"] == []
