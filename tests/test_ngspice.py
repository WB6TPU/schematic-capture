"""Feed generated SPICE netlists to ngspice to prove they parse and simulate.

Skipped when ngspice is not installed.
"""

import re
import shutil
import subprocess

import pytest

from schemcap.core import edits
from schemcap.core.model import Schematic
from schemcap.core.netlist import build_circuit
from schemcap.core.writers import get_writer

from .circuits import divider, rc_lowpass

NGSPICE = shutil.which("ngspice")
pytestmark = pytest.mark.skipif(NGSPICE is None, reason="ngspice not installed")

MODEL_TYPES = {
    "diode": "D", "zener": "D(BV=5.1)", "led": "D(N=2)", "varactor": "D(CJO=20p)", "pin_diode": "D",
    "npn": "NPN", "pnp": "PNP", "nmos": "NMOS", "pmos": "PMOS", "njf": "NJF", "pjf": "PJF",
}


def run(netlist: str, tmp_path) -> str:
    path = tmp_path / "c.cir"
    path.write_text(netlist)
    proc = subprocess.run([NGSPICE, "-b", str(path)], capture_output=True, text=True, timeout=60)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out
    assert not re.search(r"^\s*error|error:|error on line", out, re.I | re.M), out
    return out


def test_divider_operating_point(lib, tmp_path):
    sch = divider(lib)
    sch.directives = ".op\n.control\nrun\nprint v(MID)\n.endc"
    out = run(get_writer("spice").write(build_circuit(sch, lib)), tmp_path)
    assert "2.500000e+00" in out


def test_rc_lowpass_corner(lib, tmp_path):
    sch = rc_lowpass(lib)
    sch.directives = ".ac lin 1 1591.55 1591.55\n.control\nrun\nprint vdb(OUT)\n.endc"
    out = run(get_writer("spice").write(build_circuit(sch, lib)), tmp_path)
    m = re.search(r"vdb\(out\)\s*=\s*([-+0-9.e]+)", out, re.I)
    assert m, out
    assert float(m.group(1)) == pytest.approx(-3.01, abs=0.02)


@pytest.mark.parametrize("sid", sorted([
    "resistor", "capacitor", "capacitor_pol", "inductor", "potentiometer", "transformer",
    "vdc", "idc", "vsin", "vpulse", "vpwl", "vcvs", "vccs", "cccs", "ccvs",
    "diode", "zener", "led", "npn", "pnp", "nmos", "pmos", "njf", "pjf",
    "opamp", "switch", "rfport", "tline", "stub_open", "stub_short", "crystal", "varactor", "pin_diode",
]))
def test_every_spice_symbol_simulates(lib, sid, tmp_path):
    sch = Schematic(title=sid)
    comp = edits.place_component(sch, lib, sid, 0, 0)
    circuit = build_circuit(sch, lib)
    text = get_writer("spice").write(circuit).replace(".end\n", "")
    nets = sorted({net for e in circuit.elements for _n, _nm, net in e.pins})
    extra = [f"Rbias{i} {net} 0 1Meg" for i, net in enumerate(nets) if net != "0"]
    if sid in MODEL_TYPES:
        extra.append(f".model {comp.props['model']} {MODEL_TYPES[sid]}")
    extra += [".op", ".end"]
    run(text + "\n".join(extra) + "\n", tmp_path)
