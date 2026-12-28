import copy
import json

import pytest

from schemcap.core import edits, fileio
from schemcap.core.document import Document
from schemcap.core.geometry import orient, orientation_matrix, point_on_segment, snap
from schemcap.core.model import Schematic
from schemcap.core.netlist import build_circuit, check, extract, wire_crossings
from schemcap.core.refdes import annotate, next_refdes
from schemcap.core.symbols import SymbolDef, SymbolLibrary, only_adds_options
from schemcap.core.values import parse_value
from schemcap.core.writers import get_writer, render_template

from .circuits import divider, rc_lowpass


# -- geometry -------------------------------------------------------------------
def test_snap():
    assert snap(14) == 10 and snap(15) == 20 and snap(-14) == -10


@pytest.mark.parametrize("rot,expected", [(0, (10, 0)), (90, (0, 10)), (180, (-10, 0)), (270, (0, -10))])
def test_orient_clockwise(rot, expected):
    assert orient(10, 0, rot) == expected


def test_mirror_then_rotate():
    assert orient(10, 0, 0, True) == (-10, 0)
    assert orient(10, 0, 90, True) == (0, -10)


def test_matrix_matches_orient():
    for rot in (0, 90, 180, 270):
        for m in (False, True):
            m11, m12, m21, m22 = orientation_matrix(rot, m)
            x, y = 7, 3
            assert (m11 * x + m21 * y, m12 * x + m22 * y) == orient(x, y, rot, m)


def test_point_on_segment():
    assert point_on_segment((5, 0), (0, 0), (10, 0), interior_only=True)
    assert not point_on_segment((0, 0), (0, 0), (10, 0), interior_only=True)
    assert not point_on_segment((5, 1), (0, 0), (10, 0))


# -- values ---------------------------------------------------------------------
@pytest.mark.parametrize("text,value", [
    ("1k", 1e3), ("4.7k", 4.7e3), ("100n", 100e-9), ("2.2Meg", 2.2e6), ("2.2MEG", 2.2e6),
    ("10m", 10e-3), ("1u", 1e-6), ("1µ", 1e-6), ("1e-6", 1e-6), ("3.3", 3.3), ("1kOhm", 1e3),
    ("10uF", 10e-6), ("4k7", 4.7e3), ("5V", 5.0), ("-2", -2.0), (".5", 0.5), ("1G", 1e9),
])
def test_parse_value(text, value):
    assert parse_value(text) == pytest.approx(value)


@pytest.mark.parametrize("text", ["", "abc", "1..2", "k1", "1 2"])
def test_parse_value_rejects(text):
    assert parse_value(text) is None


# -- library --------------------------------------------------------------------
def test_library_loads_all_symbols(lib):
    assert len(lib) >= 40
    assert {"Passives", "Sources", "Semiconductors", "RF", "S-Parameters", "Other", "Controlled sources"} <= set(lib.categories())


def test_every_spice_template_renders(lib):
    """Place each symbol alone and check its SPICE line(s) render."""
    for sym in lib:
        if not sym.is_element:
            continue
        sch = Schematic()
        edits.place_component(sch, lib, sym.id, 0, 0)
        for k, p in [(p.key, p) for p in sym.props]:
            if p.required and not sch.components[next(iter(sch.components))].props.get(k):
                sch.components[next(iter(sch.components))].props[k] = "x.s2p" if k == "file" else "1"
        text = get_writer("spice").write(build_circuit(sch, lib))
        if sym.netlist.get("spice") is None:
            assert "has no SPICE model" in text
        else:
            body = [ln for ln in text.splitlines() if not ln.startswith(("*", "."))]
            assert body, sym.id
            assert "{" not in text and "}" not in text, (sym.id, text)


# -- templates --------------------------------------------------------------------
def test_template_optional_parts():
    assert render_template("C1 a b {v}[ IC={ic}]", {"v": "1u", "ic": ""}) == "C1 a b 1u"
    assert render_template("C1 a b {v}[ IC={ic}]", {"v": "1u", "ic": "2"}) == "C1 a b 1u IC=2"
    assert render_template("A1 [[{a} {b}]] y[ X={x}]", {"a": "n1", "b": "n2", "x": ""}) == "A1 [n1 n2] y"


# -- nets and SPICE ---------------------------------------------------------------
def test_rc_lowpass_spice(lib):
    sch = rc_lowpass(lib)
    text = get_writer("spice").write(build_circuit(sch, lib))
    lines = text.splitlines()
    assert lines[0] == "* RC low-pass"
    assert "C1 OUT 0 100n" in lines
    assert "R1 OUT IN 1k" in lines
    assert "V1 IN 0 SIN(0 1 1k 0 0 0) AC 1" in lines
    assert lines[-2:] == [".ac dec 20 10 1Meg", ".end"]


def test_rc_lowpass_has_no_errors(lib):
    issues = check(rc_lowpass(lib), lib)
    assert [i for i in issues if i.severity == "error"] == []
    assert issues == [], [str(i) for i in issues]


def test_divider_pin_to_pin_and_label(lib):
    sch = divider(lib)
    circuit = build_circuit(sch, lib)
    els = {e.refdes: e for e in circuit.elements}
    assert els["R1"].net_of(2) == "MID" == els["R2"].net_of(1)
    assert els["V1"].net_of(2) == "0" == els["R2"].net_of(2)
    assert els["V1"].net_of(1) == els["R1"].net_of(1) == "N001"


def test_crossing_wires_do_not_connect(lib):
    sch = Schematic()
    edits.add_wire_path(sch, [(0, 0), (100, 0)])
    edits.add_wire_path(sch, [(50, -50), (50, 50)])
    conn = extract(sch, lib)
    assert len(conn.nets) == 2
    assert conn.junctions == []


def test_t_junction_connects_and_gets_dot(lib):
    sch = Schematic()
    edits.add_wire_path(sch, [(0, 0), (100, 0)])
    edits.add_wire_path(sch, [(50, 0), (50, 50)])
    conn = extract(sch, lib)
    assert len(conn.nets) == 1
    assert conn.junctions == [(50, 0)]


def test_wire_over_pin_does_not_connect(lib):
    sch = Schematic()
    r = edits.place_component(sch, lib, "resistor", 0, 0)  # pins (0,-30),(0,30)
    edits.add_wire_path(sch, [(-50, -30), (50, -30)])
    conn = extract(sch, lib)
    assert (r.id, 1) in conn.unconnected_pins


def test_net_names_are_stable(lib):
    sch = divider(lib)
    a = get_writer("spice").write(build_circuit(sch, lib))
    b = get_writer("spice").write(build_circuit(Schematic.from_dict(json.loads(json.dumps(sch.to_dict()))), lib))
    assert a == b


def test_json_writer(lib):
    data = json.loads(get_writer("json").write(build_circuit(rc_lowpass(lib), lib)))
    assert data["format"] == "schemcap-circuit"
    r1 = next(e for e in data["elements"] if e["refdes"] == "R1")
    assert r1["type"] == "resistor" and r1["props"]["value"] == "1k"
    assert [p["net"] for p in r1["pins"]] == ["OUT", "IN"]
    assert set(data["nets"]) == {"0", "IN", "OUT"}


def test_rf_parts_flagged_in_spice_but_kept_in_json(lib):
    sch = Schematic()
    edits.place_component(sch, lib, "microstrip", 0, 0)
    circuit = build_circuit(sch, lib)
    assert "TL1 (microstrip) has no SPICE model" in get_writer("spice").write(circuit)
    assert json.loads(get_writer("json").write(circuit))["elements"][0]["type"] == "microstrip"


def test_microstrip_parts_and_pinless_substrate(lib):
    from schemcap.core.symbols import SymbolDef, SymbolError

    ms_ids = ["msubstrate", "mcoupled", "mbend", "mmbend", "mstep", "mtee", "mcross", "mopen", "mrstub", "mgap"]
    for sid in ms_ids:
        sym = lib.get(sid)
        assert sym.category == "Microstrip" and sym.netlist == {}
        if sid != "msubstrate":
            assert sym.ref_prefix == "MS" and sym.default_props()["subst"] == "Subst1"
    assert [len(lib.get(s).pins) for s in ms_ids] == [0, 4, 2, 2, 2, 3, 4, 1, 1, 2]

    sch = Schematic()
    sub = edits.place_component(sch, lib, "msubstrate", 0, 0)
    tee = edits.place_component(sch, lib, "mtee", 100, 0)
    assert sub.refdes == "Subst1" and tee.refdes == "MS1"
    issues = check(sch, lib)
    assert not any("Subst1" in i.message for i in issues)  # nothing to connect, nothing to warn about
    data = json.loads(get_writer("json").write(build_circuit(sch, lib)))
    by_ref = {e["refdes"]: e for e in data["elements"]}
    assert by_ref["Subst1"]["pins"] == [] and by_ref["Subst1"]["props"]["er"] == "9.8"
    assert by_ref["MS1"]["props"]["subst"] == "Subst1" and len(by_ref["MS1"]["pins"]) == 3

    base = {"id": "x", "graphics": [], "props": [], "netlist": {}}
    with pytest.raises(SymbolError, match="at least one pin"):
        SymbolDef.from_dict({**base, "pins": []})
    with pytest.raises(SymbolError, match="cannot have pins"):
        SymbolDef.from_dict({**base, "pinless": True, "pins": [{"number": 1, "at": [0, 0]}]})
    with pytest.raises(SymbolError, match="only an element"):
        SymbolDef.from_dict({**base, "pinless": True, "kind": "label", "pins": []})


def test_switch_state_selects_line(lib):
    sch = Schematic()
    s = edits.place_component(sch, lib, "switch", 0, 0)
    assert "RS1 N001 N002 1m" in get_writer("spice").write(build_circuit(sch, lib))
    s.props["state"] = "open"
    assert "RS1 N001 N002 1G" in get_writer("spice").write(build_circuit(sch, lib))


# -- checks -----------------------------------------------------------------------
def test_checks_find_problems(lib):
    sch = Schematic()
    a = edits.place_component(sch, lib, "resistor", 0, 0)
    b = edits.place_component(sch, lib, "resistor", 100, 0)
    b.refdes = a.refdes
    a.props["value"] = "abc"
    msgs = [str(i) for i in check(sch, lib)]
    assert any("used more than once" in m for m in msgs)
    assert any("is not a number" in m for m in msgs)
    assert any("not connected" in m for m in msgs)
    assert any("No ground" in m for m in msgs)


# -- refdes -----------------------------------------------------------------------
def test_refdes_auto_numbering_keeps_gaps(lib):
    sch = Schematic()
    r1 = edits.place_component(sch, lib, "resistor", 0, 0)
    r2 = edits.place_component(sch, lib, "resistor", 0, 100)
    assert (r1.refdes, r2.refdes) == ("R1", "R2")
    edits.delete_items(sch, [r1.id], [])
    assert edits.place_component(sch, lib, "resistor", 0, 200).refdes == "R3"
    assert next_refdes(sch, "C") == "C1"
    assert edits.place_component(sch, lib, "ground", 0, 0).refdes == ""


def test_annotate_orders_top_to_bottom_left_to_right(lib):
    sch = Schematic()
    a = edits.place_component(sch, lib, "resistor", 200, 0)
    b = edits.place_component(sch, lib, "resistor", 0, 0)
    c = edits.place_component(sch, lib, "resistor", 0, 100)
    annotate(sch, lib)
    assert (b.refdes, a.refdes, c.refdes) == ("R1", "R2", "R3")


# -- RF port numbers -----------------------------------------------------------------
def port_numbers(sch):
    return {c.refdes: c.props["num"] for c in sch.components.values()}


def test_placed_and_pasted_rf_ports_are_numbered_like_their_references(lib):
    sch = Schematic()
    for y in (0, 200):
        edits.place_component(sch, lib, "rfport", 0, y)
    assert port_numbers(sch) == {"P1": "1", "P2": "2"}
    edits.paste_items(sch, lib, edits.copy_items(sch, list(sch.components), []), 300, 0)
    assert port_numbers(sch) == {"P1": "1", "P2": "2", "P3": "3", "P4": "4"}


def test_renamed_rf_port_keeps_only_a_typed_number(lib):
    sch = Schematic()
    p = edits.place_component(sch, lib, "rfport", 0, 0)
    edits.set_properties(sch, p.id, refdes="P7", symbols=lib)
    assert port_numbers(sch) == {"P7": "7"}
    edits.set_properties(sch, p.id, refdes="P8", props={"num": "3"}, symbols=lib)
    assert port_numbers(sch) == {"P8": "3"}
    edits.set_properties(sch, p.id, refdes="P9", symbols=lib)
    assert port_numbers(sch) == {"P9": "3"}


def test_annotate_renumbers_rf_ports_except_typed_numbers(lib):
    sch = Schematic()
    low, high, typed = (edits.place_component(sch, lib, "rfport", 0, y) for y in (400, 0, 200))
    typed.props["num"] = "9"
    annotate(sch, lib)
    assert [(c.refdes, c.props["num"]) for c in (high, typed, low)] == [("P1", "1"), ("P2", "9"), ("P3", "3")]


def test_port_numbers_only_change_on_rf_ports(lib):
    data = copy.deepcopy(lib.get("rfport").to_dict())
    own = SymbolLibrary()
    own.add(SymbolDef.from_dict({**data, "id": "my_port", "netlist": {**data["netlist"], "type": "rfport"}}))
    own.add(SymbolDef.from_dict({**data, "id": "other"}))
    sch = Schematic()
    numbers = [edits.place_component(sch, own, sid, 0, 0).props["num"] for sid in ("my_port", "my_port", "other")]
    assert numbers == ["1", "2", "1"]


def test_loading_keeps_saved_port_numbers(lib, tmp_path):
    sch = Schematic()
    for y in (0, 200):
        edits.place_component(sch, lib, "rfport", 0, y).props["num"] = "1"  # as saved by 0.2.6
    fileio.save(sch, lib, tmp_path / "ports.schx")
    loaded, _ = fileio.load(tmp_path / "ports.schx", lib)
    assert port_numbers(loaded) == {"P1": "1", "P2": "1"}


# -- editing ------------------------------------------------------------------------
def test_move_stretches_attached_wires(lib):
    sch = Schematic()
    r = edits.place_component(sch, lib, "resistor", 0, 0)
    (w,) = edits.add_wire_path(sch, [(0, 30), (0, 100)])
    edits.move_items(sch, lib, [r.id], [], 50, 0)
    assert (w.a, w.b) == ((50, 30), (0, 100))


def test_rotate_keeps_wires_attached(lib):
    sch = Schematic()
    r = edits.place_component(sch, lib, "resistor", 0, 0)
    (w,) = edits.add_wire_path(sch, [(0, 30), (0, 100)])
    edits.rotate_components(sch, lib, [r.id])
    assert r.rotation == 90
    assert w.a == r.pin_position(lib.get("resistor"), 2) == (-30, 0)
    assert not extract(sch, lib).unconnected_pins.issuperset({(r.id, 2)})


def test_mirror_is_horizontal_on_screen(lib):
    sch = Schematic()
    q = edits.place_component(sch, lib, "npn", 0, 0)
    sym = lib.get("npn")
    base_before = q.pin_position(sym, 2)
    edits.mirror_components(sch, lib, [q.id])
    assert q.pin_position(sym, 2) == (-base_before[0], base_before[1])
    edits.rotate_components(sch, lib, [q.id])
    edits.mirror_components(sch, lib, [q.id])
    # mirrored twice: same as just rotated
    q2 = edits.place_component(Schematic(), lib, "npn", 0, 0, rotation=90)
    assert q.pin_positions(sym) == q2.pin_positions(sym)


def test_collinear_wires_merge(lib):
    sch = Schematic()
    edits.add_wire_path(sch, [(0, 0), (50, 0)])
    edits.add_wire_path(sch, [(50, 0), (100, 0)])
    assert len(sch.wires) == 1
    (w,) = sch.wires.values()
    assert {w.a, w.b} == {(0, 0), (100, 0)}


def test_copy_paste_renumbers(lib):
    sch = rc_lowpass(lib)
    ids = [c.id for c in sch.components.values() if c.refdes == "R1"]
    clip = edits.copy_items(sch, ids, [])
    new, _, _ = edits.paste_items(sch, lib, clip, 0, 200)
    assert sch.components[new[0]].refdes == "R2"


def test_document_undo_redo_and_dirty(lib):
    doc = Document(lib)
    assert not doc.dirty
    doc.edit("Place R", lambda s: edits.place_component(s, lib, "resistor", 0, 0))
    assert doc.dirty and len(doc.schematic.components) == 1
    doc.undo()
    assert not doc.dirty and len(doc.schematic.components) == 0
    doc.redo()
    assert len(doc.schematic.components) == 1
    doc.mark_saved()
    assert not doc.dirty
    doc.edit("noop", lambda s: None)
    assert not doc.dirty and doc.undo_text == "Place R"


def test_document_edit_rolls_back_on_error(lib):
    doc = Document(lib)

    def bad(s):
        edits.place_component(s, lib, "resistor", 0, 0)
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        doc.edit("bad", bad)
    assert doc.schematic.components == {} and not doc.can_undo


# -- files -------------------------------------------------------------------------
def test_save_load_round_trip(lib, tmp_path):
    sch = rc_lowpass(lib)
    path = tmp_path / "rc.schx"
    fileio.save(sch, lib, path)
    loaded, warnings = fileio.load(path, lib)
    assert warnings == []
    assert loaded.to_dict() == sch.to_dict()
    fileio.save(loaded, lib, tmp_path / "rc2.schx")
    assert path.read_text() == (tmp_path / "rc2.schx").read_text()


def test_load_uses_embedded_symbol_when_library_lacks_it(lib, tmp_path):
    from schemcap.core.symbols import SymbolLibrary

    sch = rc_lowpass(lib)
    text = fileio.dumps(sch, lib)
    empty = SymbolLibrary()
    loaded, warnings = fileio.loads(text, empty)
    assert len(loaded.components) == len(sch.components)
    assert warnings and "copy saved in the file" in warnings[0]


def test_load_rejects_other_files(lib):
    with pytest.raises(fileio.FileFormatError):
        fileio.loads('{"hello": 1}', lib)
    with pytest.raises(fileio.FileFormatError):
        fileio.loads('{"format": "schemcap-schematic", "version": 99}', lib)


@pytest.mark.parametrize("n", range(1, 9))
def test_sparameter_blocks(lib, n):
    sym = lib.get(f"sparam{n}")
    assert sym.category == "S-Parameters"
    assert [p.number for p in sym.pins] == list(range(1, n + 2))
    assert sym.pins[-1].name == "gnd"
    sch = Schematic()
    c = edits.place_component(sch, lib, sym.id, 0, 0)
    c.props["file"] = f"amp.s{n}p"
    data = json.loads(get_writer("json").write(build_circuit(sch, lib)))
    (el,) = data["elements"]
    assert el["type"] == f"sparam{n}" and len(el["pins"]) == n + 1
    assert el["props"]["file"] == f"amp.s{n}p"
    assert "has no SPICE model" in get_writer("spice").write(build_circuit(sch, lib))


@pytest.mark.parametrize("gid", ["and", "nand", "or", "nor", "xor", "xnor"])
@pytest.mark.parametrize("n", [2, 3, 4])
def test_logic_gates(lib, gid, n):
    sym = lib.get(f"{gid}{n}")
    assert sym.category == "Logic"
    assert [p.name for p in sym.pins] == [f"in{k}" for k in range(1, n + 1)] + ["out"]
    assert all(p.x % 10 == 0 and p.y % 10 == 0 for p in sym.pins)
    sch = Schematic()
    edits.place_component(sch, lib, sym.id, 0, 0)
    text = get_writer("spice").write(build_circuit(sch, lib))
    assert f"d_{gid}(" in text and "[" in text


@pytest.mark.parametrize("sid", ["inverter", "inverter_diff", "buffer", "schmitt_buffer", "schmitt_buffer_diff",
                                 "schmitt_inverter", "dff", "srff", "jkff"])
def test_other_logic_symbols(lib, sid):
    sym = lib.get(sid)
    assert sym.category == "Logic"
    assert all(p.x % 10 == 0 and p.y % 10 == 0 for p in sym.pins)


# -- symbol versions kept by schematics ------------------------------------------
def _changed_library(sid="resistor"):
    from schemcap.core.symbols import SymbolDef, load_builtin_library

    lib2 = load_builtin_library()
    data = copy.deepcopy(lib2.get(sid).to_dict())
    data["graphics"].append({"type": "circle", "center": [0, 0], "r": 3, "fill": True})
    lib2.add(SymbolDef.from_dict(data))
    return lib2


def test_saved_parts_get_new_choices_and_blank_properties(lib, tmp_path):
    """Schematics saved before the digital blocks had drop-down lists get them on opening."""
    sch = Schematic()
    comp = edits.place_component(sch, lib, "dig_demod", 0, 0)
    comp.props.pop("data")
    comp.props["scheme"] = "8psk"
    doc = fileio.to_document(sch, lib)
    old = copy.deepcopy(doc["symbols"]["dig_demod"])
    old["props"] = [{k: v for k, v in p.items() if k != "choices"} for p in old["props"] if p["key"] != "data"]
    old["props"][1]["label"] = "Modulation scheme"
    for saved in ({"dig_demod": old}, {"dig_demod@12345678": {**old, "id": "dig_demod@12345678", "baseId": "dig_demod"}}):
        doc["symbols"] = saved
        doc["components"][0]["symbol"] = next(iter(saved))
        loaded, warnings = fileio.loads(json.dumps(doc), lib)
        (part,) = loaded.components.values()
        assert part.symbol_id == "dig_demod" and part.props["scheme"] == "8psk" and not warnings
    # a changed default could change results, so then the file's copy stays
    doc["symbols"]["dig_demod@12345678"]["props"][0]["default"] = "10Meg"
    loaded, warnings = fileio.loads(json.dumps(doc), lib)
    assert next(iter(loaded.components.values())).symbol_id.startswith("dig_demod@") and warnings


def test_modulator_data_pin_is_needed_only_for_external_data(lib):
    sch = Schematic()
    mod = edits.place_component(sch, lib, "dig_mod", 0, 0)
    edits.place_component(sch, lib, "dig_demod", 80, 0)  # touches the output

    def open_pins():
        return [i.message for i in check(sch, lib) if i.message.startswith(f"{mod.refdes} pin")]

    assert (mod.id, 2) in extract(sch, lib).unconnected_pins and not open_pins()
    mod.props["data"] = "external"
    assert open_pins() == [f"{mod.refdes} pin in is not connected."]


def test_saved_modulator_gets_the_data_pin_and_keeps_its_net_names(lib):
    """Schematics from before the external data input: same nets, no warning, new choice."""
    sch = Schematic()
    edits.place_component(sch, lib, "dig_mod", 0, 0)
    edits.place_component(sch, lib, "dig_demod", 80, 0)
    doc = fileio.to_document(sch, lib)
    old = copy.deepcopy(doc["symbols"]["dig_mod"])
    old["pins"] = old["pins"][:1]
    old["graphics"] = [g for g in old["graphics"] if g.get("points", [[0]])[0][0] != -40]
    old["props"] = [p for p in old["props"] if p["key"] not in ("threshold", "data_delay")]
    assert len(old["graphics"]) == len(doc["symbols"]["dig_mod"]["graphics"]) - 1
    doc["symbols"]["dig_mod"] = old
    before = SymbolLibrary()
    for sym in lib:
        before.add(SymbolDef.from_dict(old) if sym.id == "dig_mod" else sym)
    was = {e.refdes: e.pins for e in build_circuit(sch, before).elements}

    loaded, warnings = fileio.loads(json.dumps(doc), lib)
    assert not warnings and {c.symbol_id for c in loaded.components.values()} == {"dig_mod", "dig_demod"}
    now = {e.refdes: e.pins for e in build_circuit(loaded, lib).elements}
    for ref, pins in was.items():
        assert now[ref][:len(pins)] == pins
    # a new pin that is always needed is a different part: the file's copy stays
    always = copy.deepcopy(lib.get("dig_mod").to_dict())
    always["pins"][1].pop("neededWhen")
    assert only_adds_options(old, lib.get("dig_mod").to_dict()) and not only_adds_options(old, always)


def test_schematic_keeps_its_saved_symbol(lib, tmp_path):
    sch = Schematic()
    edits.place_component(sch, lib, "resistor", 0, 0)
    path = tmp_path / "a.schx"
    fileio.save(sch, lib, path)
    original = lib.get("resistor").graphics

    lib2 = _changed_library()
    loaded, warnings = fileio.load(path, lib2)
    (comp,) = loaded.components.values()
    assert comp.symbol_id.startswith("resistor@")
    assert lib2.get(comp.symbol_id).graphics == original
    assert any("keeps its saved versions" in w and "resistor" in w for w in warnings)
    assert all(s.id == s.base_id for syms in lib2.categories().values() for s in syms)  # copies hidden
    data = json.loads(get_writer("json").write(build_circuit(loaded, lib2)))
    assert data["elements"][0]["type"] == "resistor"

    # saved again and opened elsewhere, it is still the same copy under the same id
    fileio.save(loaded, lib2, path)
    lib3 = _changed_library()
    again, warnings = fileio.load(path, lib3)
    (comp3,) = again.components.values()
    assert comp3.symbol_id == comp.symbol_id and lib3.get(comp3.symbol_id).graphics == original
    assert any("resistor" in w for w in warnings)


def test_unchanged_symbols_load_quietly(lib, tmp_path):
    sch = Schematic()
    edits.place_component(sch, lib, "resistor", 0, 0)
    path = tmp_path / "a.schx"
    fileio.save(sch, lib, path)
    loaded, warnings = fileio.load(path, lib)
    assert warnings == [] and next(iter(loaded.components.values())).symbol_id == "resistor"


def test_write_editable_copy(lib, tmp_path):
    from schemcap.core.symbols import SymbolError, SymbolLibrary, write_editable_copy

    path = write_editable_copy(lib, "diode", "my_diode", tmp_path)
    mine = SymbolLibrary()
    mine.load_dir(tmp_path)
    sym = mine.get("my_diode")
    assert sym.category == "Custom" and sym.pins == lib.get("diode").pins
    assert mine.paths["my_diode"] == path
    with pytest.raises(SymbolError):
        write_editable_copy(lib, "diode", "resistor", tmp_path)
    with pytest.raises(SymbolError):
        write_editable_copy(lib, "diode", "bad id!", tmp_path)


# -- per-part "show" overrides ----------------------------------------------------
def test_shown_override_round_trip_and_defaults(lib):
    sch = Schematic()
    c = edits.place_component(sch, lib, "lpf", 0, 0)
    assert c.refdes == "X1" and c.to_dict().get("show") is None
    edits.set_properties(sch, c.id, shown={"order": True, "f0": False}, symbols=lib)
    assert c.shown == {"order": True, "f0": False}
    again = type(c).from_dict(json.loads(json.dumps(c.to_dict())))
    assert again.shown == c.shown
    edits.set_properties(sch, c.id, shown={"f0": True}, symbols=lib)
    assert c.shown == {"order": True}


def test_filter_blocks(lib):
    for sid, band in (("lpf", False), ("hpf", False), ("bpf", True), ("bsf", True)):
        sym = lib.get(sid)
        assert sym.category == "Filters" and [p.name for p in sym.pins] == ["in", "out"]
        keys = [p.key for p in sym.props]
        assert ("bw" in keys) == band and {"f0", "order", "type", "z0"} <= set(keys)


def test_system_blocks(lib):
    ids = ["sys_iqmod", "sys_ber", "sys_noise", "sys_pulse_shaper", "sys_bitstream", "sys_math", "sys_delay",
           "sys_freq_shift", "sys_attenuator", "sys_slicer", "sys_function", "sys_dqpsk_enc"]
    assert sorted(s.id for s in lib.categories()["System"]) == sorted(ids)
    for sid in ids:
        sym = lib.get(sid)
        assert sym.ref_prefix == "X" and "spice" not in sym.netlist
    assert [p.name for p in lib.get("sys_iqmod").pins] == ["I", "Q", "out"]
    assert [p.name for p in lib.get("sys_bitstream").pins] == ["out"]
    assert len(lib.get("sys_dqpsk_enc").pins) == 4
    shown = {sid: [p.key for p in lib.get(sid).props if p.show] for sid in ids}
    assert shown["sys_iqmod"] == ["I", "Q"] and shown["sys_attenuator"] == ["L"]
    assert "multiplication" in lib.get("sys_math").props[0].choices


def test_mixers(lib):
    expect = {
        "mixer": ["in", "lo", "out"],
        "mixer_diff": ["RF+", "RF-", "LO+", "LO-", "IF+", "IF-"],
        "mixer_diff_lo": ["RF", "LO+", "LO-", "IF"],
        "mixer_diff_if": ["RF", "LO", "IF+", "IF-"],
        "mixer_diff_rf": ["RF+", "RF-", "LO", "IF"],
    }
    for sid, names in expect.items():
        sym = lib.get(sid)
        assert sym.category == "RF" and sym.ref_prefix == "MX" and "spice" not in sym.netlist
        assert [p.name for p in sym.pins] == names
        assert [p.number for p in sym.pins] == list(range(1, len(names) + 1))
        assert {"gain", "nf", "z0"} <= {p.key for p in sym.props}


def test_rf_amplifiers(lib):
    expect = {
        "rf_amp": ["in", "out"],
        "rf_amp_diff_out": ["in", "out+", "out-"],
        "rf_amp_diff_in": ["in+", "in-", "out"],
        "rf_amp_diff": ["in+", "in-", "out+", "out-"],
    }
    for sid, names in expect.items():
        sym = lib.get(sid)
        assert sym.category == "RF" and sym.ref_prefix == "A" and "spice" not in sym.netlist
        assert [p.name for p in sym.pins] == names
        assert [p.number for p in sym.pins] == list(range(1, len(names) + 1))
        assert all(p.x % 10 == 0 and p.y % 10 == 0 for p in sym.pins)
        assert {"gain", "nf", "oip3", "oip2", "z0"} <= {p.key for p in sym.props}


def test_digital_modulation_blocks(lib):
    scheme = ["scheme", "symbol_rate", "pulse", "alpha", "span", "bt", "h"]
    expect = {
        "dig_mod": (["out", "in"], ["fc", "power", *scheme, "data", "data_seed", "threshold", "data_delay", "phase"]),
        "dig_demod": (["in", "out"], ["fc", *scheme, "data"]),
        "channel": (["in", "out"], ["loss", "ebn0", "bit_rate", "cn0", "freq_offset", "phase", "delay", "paths",
                                    "fading", "doppler", "k_factor"]),
    }
    sch = Schematic()
    for k, (sid, (pins, keys)) in enumerate(expect.items()):
        sym = lib.get(sid)
        assert sym.category == "Modulation" and "spice" not in sym.netlist
        assert [p.name for p in sym.pins] == pins
        assert all(p.x % 10 == 0 and p.y % 10 == 0 for p in sym.pins)
        assert [p.key for p in sym.props] == keys
        edits.place_component(sch, lib, sid, 80 * k, 0)  # pins touch: mod -> channel -> demod chain
    assert next(p for p in lib.get("channel").props if p.key == "fading").choices == ("none", "rayleigh", "rician")
    for sid in ("dig_mod", "dig_demod"):  # the names rfsim accepts
        choices = {p.key: p.choices for p in lib.get(sid).props}
        assert choices["scheme"] == ("bpsk", "qpsk", "8psk", "16qam", "64qam", "ook", "2fsk", "4fsk", "msk", "gmsk", "gfsk")
        assert choices["data"] == ("prbs7", "prbs9", "prbs11", "prbs15", "prbs20", "prbs23", "prbs31", "random",
                                   *(["external"] if sid == "dig_mod" else []))
    # nothing on the demodulator is set until the user sets it
    assert all(p.default == "" and not p.required for p in lib.get("dig_demod").props)
    els = {e["type"]: e for e in json.loads(get_writer("json").write(build_circuit(sch, lib)))["elements"]}
    assert set(els) == set(expect)
    assert els["dig_demod"]["props"]["scheme"] == ""


def test_data_encoder(lib):
    sym = lib.get("data_enc")
    assert sym.category == "Modulation" and "spice" not in sym.netlist
    props = {p.key: p for p in sym.props}
    assert list(props) == ["code", "bit_rate", "line", "first_bit", "high", "low", "data", "data_seed", "threshold",
                           "data_delay"]
    # the names rfsim accepts
    line_codes = ("nrz-l", "nrz-i", "manchester", "diff-manchester", "bipolar")
    assert props["code"].choices == (*line_codes, "4b5b", "8b10b") and props["line"].choices == line_codes
    assert props["first_bit"].choices == ("msb", "lsb")
    assert props["data"].choices == next(p for p in lib.get("dig_mod").props if p.key == "data").choices

    sch = Schematic()
    enc = edits.place_component(sch, lib, "data_enc", 0, 0)
    mod = edits.place_component(sch, lib, "dig_mod", 80, 0)  # its input touches the encoder's output
    mod.props["data"] = "external"

    def messages():
        return [i.message for i in check(sch, lib) if i.message.startswith(f"{enc.refdes} ")]

    assert not messages()  # built-in data: the input may stay open
    els = json.loads(get_writer("json").write(build_circuit(sch, lib)))["elements"]
    nets = {(e["refdes"], p["name"]): p["net"] for e in els for p in e["pins"]}
    assert nets[enc.refdes, "out"] == nets[mod.refdes, "in"]
    enc.props["data"] = "external"
    assert messages() == [f"{enc.refdes} pin in is not connected."]


def test_data_decoder_follows_the_encoder(lib):
    enc, dec = ({p.key: p for p in lib.get(sid).props} for sid in ("data_enc", "data_dec"))
    assert list(dec) == ["code", "bit_rate", "line", "first_bit", "polarity", "threshold"]
    assert all(p.default == "" and not p.required for p in dec.values())  # blank = as the encoder
    assert all(dec[key].choices == enc[key].choices for key in ("code", "line", "first_bit"))
    assert dec["polarity"].choices == ("normal", "inverted")
    assert [p.name for p in lib.get("data_dec").pins] == ["in", "out"] and "spice" not in lib.get("data_dec").netlist


def test_loop_blocks(lib):
    expect = {
        "pll": ["fc", "bw", "damping", "detector", "n", "r", "power", "phase", "kvco", "range", "pn", "pn_offset"],
        "agc": ["level", "attack", "decay", "hang", "max_gain", "min_gain", "nf", "slope"],
    }
    for sid, keys in expect.items():
        sym = lib.get(sid)
        assert sym.category == "Modulation" and "spice" not in sym.netlist
        assert [p.name for p in sym.pins] == ["in", "out", "ctrl"]
        assert all(p.x % 10 == 0 and p.y % 10 == 0 for p in sym.pins)
        assert [p.key for p in sym.props] == keys
    detector = next(p for p in lib.get("pll").props if p.key == "detector")
    assert detector.default == "pfd" and detector.choices == ("pfd", "mixer", "bpsk", "qpsk")


def test_differential_opamp(lib):
    sym = lib.get("opamp_diff")
    assert [p.name for p in sym.pins] == ["+", "-", "out+", "out-"]
    assert all(p.x % 10 == 0 and p.y % 10 == 0 for p in sym.pins)
    sch = Schematic()
    edits.place_component(sch, lib, "opamp_diff", 0, 0)
    text = get_writer("spice").write(build_circuit(sch, lib))
    assert "VU1cm U1_cm 0 0" in text and text.count("EU1") == 3


# -- text comments ---------------------------------------------------------------
def test_notes_edit_and_round_trip(lib, tmp_path):
    sch = rc_lowpass(lib)
    before = get_writer("spice").write(build_circuit(sch, lib))
    assert "notes" not in sch.to_dict()  # files without comments are unchanged
    n = edits.place_note(sch, "Corner at 1.6 kHz\nC1 is film  ", 100, -80, size=14)
    assert edits.place_note(sch, "   ", 0, 0) is None
    assert (n.text, n.size) == ("Corner at 1.6 kHz\nC1 is film", 14)
    edits.set_note(sch, n.id, size=500)
    assert n.size == 72
    edits.move_items(sch, lib, [], [], 10, 20, note_ids=[n.id])
    assert (n.x, n.y) == (110, -60)
    # comments never reach the netlist
    assert get_writer("spice").write(build_circuit(sch, lib)) == before
    assert not check(sch, lib) or all(n.id not in i.item_ids for i in check(sch, lib))

    path = tmp_path / "noted.schx"
    fileio.save(sch, lib, path)
    loaded, _ = fileio.load(path, lib)
    assert loaded.notes[n.id].to_dict() == n.to_dict()

    clip = edits.copy_items(sch, [], [], [n.id])
    _, _, (new_id,) = edits.paste_items(sch, lib, clip, 0, 100)
    assert new_id != n.id and sch.notes[new_id].y == n.y + 100
    edits.set_note(sch, new_id, text="")  # blank text deletes it
    assert new_id not in sch.notes
    edits.delete_items(sch, [], [], [n.id])
    assert not sch.notes


def test_note_undo(lib):
    doc = Document(lib)
    note = doc.edit("Add text", lambda s: edits.place_note(s, "hello", 0, 0))
    doc.edit("Edit text", lambda s: edits.set_note(s, note.id, text="hello world"))
    assert doc.schematic.notes[note.id].text == "hello world"
    doc.undo()
    assert doc.schematic.notes[note.id].text == "hello"
    doc.undo()
    assert not doc.schematic.notes


def test_wire_crossings_only_where_wires_do_not_connect():
    sch = Schematic()
    edits.add_wire_path(sch, [(0, 0), (100, 0)])
    edits.add_wire_path(sch, [(50, -50), (50, 50)])   # crosses: a hop
    edits.add_wire_path(sch, [(80, 0), (80, 40)])     # T-junction: joins, no hop
    edits.add_wire_path(sch, [(100, -30), (100, 30)])  # meets the end of the first wire: no hop
    edits.add_wire_path(sch, [(-20, 20), (120, 20)])  # crosses the vertical wires at x=50, 80 and 100
    found = wire_crossings(sch.wires.values())
    assert [c.point for c in found] == [(50, 0), (50, 20), (80, 20), (100, 20)]
    c = found[0]
    assert sch.wires[c.horizontal].y1 == sch.wires[c.horizontal].y2 == 0
    assert sch.wires[c.vertical].x1 == sch.wires[c.vertical].x2 == 50
