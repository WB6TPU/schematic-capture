"""Subsystem blocks: exporting the schematics that other schematics use as blocks."""

import json

import pytest

from schemcap.core import fileio
from schemcap.core.model import Component, Schematic, Wire
from schemcap.core.netlist import build_circuit
from schemcap.core.subsystems import SubsystemError, export_subsystems


def place(sch, symbol, refdes, x, y=0, **props):
    comp = Component(symbol, x, y, refdes, props={k: str(v) for k, v in props.items()})
    sch.components[comp.id] = comp
    return comp


def label(sch, net, x, y=0):
    place(sch, "netlabel", "", x, y, net=net)


def chain(lib, path, *blocks):
    """Two-pin blocks in a row from a net labelled ``in`` to one labelled ``out``."""
    sch = Schematic()
    x = 0
    label(sch, "in", 0)
    for symbol, refdes, props in blocks:
        half = max(abs(p.x) for p in lib.get(symbol).pins)
        place(sch, symbol, refdes, x + half, **props)
        w = Wire(x + 2 * half, 0, x + 2 * half + 20, 0)
        sch.wires[w.id] = w
        x += 2 * half + 20
    label(sch, "out", x)
    fileio.save(sch, lib, path)
    return sch


AMP = ("rf_amp", "A1", {"gain": 20})


def test_symbols_have_the_simulators_pins(lib):
    pins = {s: [p.name for p in lib.get(s).pins] for s in ("subsys", "subsys_lo", "subsys_out2", "subsys_src")}
    assert pins == {"subsys": ["in", "out"], "subsys_lo": ["in", "lo", "out"],
                    "subsys_out2": ["in", "out1", "out2"], "subsys_src": ["out"]}


def test_exports_nested_schematics_once_and_leaves_unchanged_files(lib, tmp_path):
    (tmp_path / "parts").mkdir()
    chain(lib, tmp_path / "parts" / "amp.schx", AMP)
    chain(lib, tmp_path / "strip.schx", ("subsys", "U1", {"file": "parts/amp.schx"}),
          ("subsys", "U2", {"file": "parts/amp"}))
    top = chain(lib, tmp_path / "top.schx", ("subsys", "U1", {"file": "strip.schx", "params": "U1.A1.gain=10"}))
    circuit = build_circuit(top, lib)
    out = export_subsystems(circuit, tmp_path, lib, tmp_path / "top.schx")
    assert sorted(p.name for p in out) == ["amp.json", "strip.json"]
    data = json.loads((tmp_path / "strip.json").read_text())
    assert [e["type"] for e in data["elements"]] == ["subsys", "subsys"]
    assert {"in", "out"} <= set(data["nets"])
    before = (tmp_path / "strip.json").stat().st_mtime_ns
    export_subsystems(circuit, tmp_path, lib)
    assert (tmp_path / "strip.json").stat().st_mtime_ns == before


def test_problems_are_reported(lib, tmp_path):
    top = chain(lib, tmp_path / "top.schx", ("subsys", "U1", {"file": "strip.schx"}))
    circuit = build_circuit(top, lib)
    with pytest.raises(SubsystemError, match="U1.*not found"):
        export_subsystems(circuit, tmp_path, lib)
    (tmp_path / "strip.json").write_text("{}")  # exported elsewhere: used as it is
    assert export_subsystems(circuit, tmp_path, lib) == []
    chain(lib, tmp_path / "strip.schx", ("subsys", "U1", {"file": "top.schx"}))
    with pytest.raises(SubsystemError, match="contains itself"):
        export_subsystems(circuit, tmp_path, lib, tmp_path / "top.schx")
    chain(lib, tmp_path / "strip.schx", ("rf_amp", "A1", {"gain": "lots"}))
    with pytest.raises(SubsystemError, match="strip.schx"):
        export_subsystems(circuit, tmp_path, lib)
