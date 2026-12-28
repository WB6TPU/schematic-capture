"""Symbol modes: which symbols suit the simulator in use.

A mode is General (every symbol) or one simulator, described by the part types
it accepts. The type is what the JSON circuit calls ``type``: the symbol's
``netlist.type``, else its id. The lists are kept here and not in the symbol
files because a new field there would make every saved schematic treat the
symbol as changed.

Update a list when its simulator gains or loses a part:

* rfsim: ``rfsim.blocks.REGISTRY`` (https://github.com/raya1000/rf-system-simulator)
* cktsim: ``cktsim.core.devices.PARTS`` (https://github.com/raya1000/cktsim)

``tests/test_modes.py`` compares them with the simulators when those are
installed. A program built on the editor passes its own list instead, by
overriding ``MainWindow.symbol_modes``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .symbols import SymbolDef

RFSIM_TYPES = frozenset("""
    vsin audio_file
    attenuator rf_amp combiner mixer
    lpf hpf bpf bsf
    sparam1 sparam2 sparam3 sparam4 sparam5 sparam6 sparam7 sparam8
    am_mod dsb_mod ssb_mod fm_mod pm_mod
    envelope_det product_det fm_det pm_det
    data_enc data_dec dig_mod dig_demod channel
    pll agc
""".split())

CKTSIM_TYPES = frozenset("""
    resistor capacitor capacitor_pol inductor coupling potentiometer switch crystal
    transformer ideal_xfmr
    vdc vsin vpulse vpwl idc rfport
    vcvs vccs ccvs cccs
    opamp opamp_diff
    tline stub_open stub_short coupled_lines
    diode zener led varactor pin_diode diode_bridge
    npn pnp nmos pmos njf pjf
""".split())


def part_type(sym: SymbolDef) -> str:
    """The type a simulator sees for this symbol."""
    return sym.netlist.get("type") or sym.base_id


@dataclass(frozen=True)
class SymbolMode:
    id: str  # saved in the settings
    name: str
    types: frozenset[str] | None = None  # part types the simulator accepts; None = every symbol
    subsystems: bool = False  # also accepts blocks that stand for another schematic

    def supports(self, sym: SymbolDef, props: Mapping[str, str] | None = None) -> bool:
        """Whether the simulator can use the symbol. ``props`` are a placed part's values."""
        if self.types is None or not sym.is_element:  # ground and net labels only name nets
            return True
        kind = part_type(sym)
        if kind in self.types:
            return True
        if not self.subsystems:
            return False
        if kind.lower().startswith("subsys"):
            return True
        # a custom block with its own pin names is a subsystem if its file is a schematic
        if sym.prop("file") is None:
            return False
        file = {**sym.default_props(), **(props or {})}.get("file", "").strip().lower()
        return not file or file.endswith((".schx", ".json"))


GENERAL = SymbolMode("general", "General")
RFSIM = SymbolMode("rfsim", "rfsim", RFSIM_TYPES, subsystems=True)
CKTSIM = SymbolMode("cktsim", "cktsim", CKTSIM_TYPES)
MODES = (GENERAL, RFSIM, CKTSIM)
