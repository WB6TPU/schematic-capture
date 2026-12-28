"""Symbol modes: the parts each simulator can use."""

import json

import pytest

from schemcap.core import edits
from schemcap.core.model import Schematic
from schemcap.core.modes import CKTSIM, CKTSIM_TYPES, GENERAL, RFSIM, RFSIM_TYPES
from schemcap.core.netlist import build_circuit, check
from schemcap.core.symbols import SymbolDef, SymbolLibrary, custom_copy


def test_modes_pick_the_parts_each_simulator_has(lib):
    def ids(mode):
        return {s.id for s in lib if mode.supports(s)}

    assert ids(GENERAL) == {s.id for s in lib}
    assert ids(RFSIM) & ids(CKTSIM) == {"ground", "netlabel", "power", "vsin"}
    assert {"mixer", "combiner3", "subsys_lo", "sparam2"} <= ids(RFSIM)  # combiner3 exports as "combiner"
    assert {"resistor", "npn", "tline"} <= ids(CKTSIM)
    for sid in ("and2", "microstrip", "sys_attenuator", "scr"):
        assert sid not in ids(RFSIM) | ids(CKTSIM)


def test_every_listed_type_has_a_symbol(lib):
    types = {s.netlist.get("type") or s.id for s in lib}
    assert RFSIM_TYPES <= types
    assert CKTSIM_TYPES - types == {"coupling"}  # a symbol cktsim adds itself


def test_lists_match_the_simulators():
    """Runs where a simulator is installed; schemcap itself does not need them."""
    try:
        from rfsim.blocks import REGISTRY
    except ImportError:
        REGISTRY = None
    try:
        from cktsim.core.devices import PARTS
    except ImportError:
        PARTS = None
    if REGISTRY is None and PARTS is None:
        pytest.skip("neither rfsim nor cktsim is installed")
    if REGISTRY is not None:
        assert set(REGISTRY) == RFSIM_TYPES
    if PARTS is not None:
        assert set(PARTS) == CKTSIM_TYPES


def test_a_custom_block_with_a_schematic_file_is_a_subsystem(lib):
    data = {**lib.get("subsys").to_dict(), "id": "my_strip"}
    data["netlist"] = {}
    sym = SymbolDef.from_dict(data)
    assert RFSIM.supports(sym, {"file": "strip.schx"}) and RFSIM.supports(sym, {"file": ""})
    assert not RFSIM.supports(sym, {"file": "strip.wav"})
    assert not CKTSIM.supports(sym, {"file": "strip.schx"})


def test_checks_name_parts_the_simulator_lacks(lib):
    sch = Schematic()
    edits.place_component(sch, lib, "resistor", 0, 0)
    edits.place_component(sch, lib, "mixer", 200, 0)

    def unsupported(**kw):
        return [i.message for i in check(sch, lib, **kw) if "not supported" in i.message]

    assert unsupported() == unsupported(mode=GENERAL) == []
    assert unsupported(mode=RFSIM) == ["R1 (Resistor) is not supported by rfsim."]
    (message,) = unsupported(mode=CKTSIM)
    assert "(Mixer) is not supported by cktsim" in message


def test_a_custom_copy_simulates_as_the_original(lib):
    before = json.dumps(lib.get("resistor").to_dict())
    mine = SymbolLibrary()
    mine.add(SymbolDef.from_dict(custom_copy(lib.get("resistor"), "my_r")))
    mine.add(SymbolDef.from_dict(custom_copy(lib.get("combiner3"), "my_sum")))
    mine.add(SymbolDef.from_dict(custom_copy(mine.get("my_r"), "my_r2")))  # a copy of a copy
    assert json.dumps(lib.get("resistor").to_dict()) == before
    sch = Schematic()
    for n, sid in enumerate(("my_r", "my_sum", "my_r2")):
        edits.place_component(sch, mine, sid, 200 * n, 0)
    types = sorted(e.to_dict()["type"] for e in build_circuit(sch, mine).elements)
    assert types == ["combiner", "resistor", "resistor"]
    assert CKTSIM.supports(mine.get("my_r")) and RFSIM.supports(mine.get("my_sum"))
    assert "type" not in custom_copy(lib.get("ground"), "my_gnd").get("netlist", {})
