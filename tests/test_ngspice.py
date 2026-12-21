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
    "diode": "D", "diode_bridge": "D", "zener": "D(BV=5.1)", "led": "D(N=2)", "varactor": "D(CJO=20p)", "pin_diode": "D",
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
    "diode", "diode_bridge", "zener", "led", "npn", "pnp", "nmos", "pmos", "njf", "pjf",
    "opamp", "opamp_diff", "switch", "rfport", "tline", "stub_open", "stub_short", "crystal", "varactor", "pin_diode", "scr", "diac", "triac",
    "inverter", "inverter_diff", "buffer", "schmitt_buffer", "schmitt_buffer_diff", "schmitt_inverter", "dff", "srff",
    "jkff", *[f"{g}{n}" for g in ("and", "nand", "or", "nor", "xor", "xnor") for n in (2, 3, 4)],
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


GATE_FN = {
    "and": all, "nand": lambda b: not all(b), "or": any, "nor": lambda b: not any(b),
    "xor": lambda b: sum(b) % 2 == 1, "xnor": lambda b: sum(b) % 2 == 0,
}


def _logic_netlist(lib, sid, sources, directives):
    """Place ``sid`` with its pins on nets P1, P2…; ``sources`` maps pin number to a source line body."""
    sch = Schematic(title=sid)
    comp = edits.place_component(sch, lib, sid, 0, 0)
    sym = lib.get(sid)
    for p in sym.pins:
        x, y = comp.pin_position(sym, p.number)
        lbl = edits.place_component(sch, lib, "netlabel", x, y)
        lbl.props["net"] = f"P{p.number}"
    text = get_writer("spice").write(build_circuit(sch, lib)).replace(".end\n", "")
    extra = [f"V{k} P{k} 0 {body}" for k, body in sources.items()]
    extra += [f"R{p.number} P{p.number} 0 1Meg" for p in sym.pins if p.number not in sources]
    return text + "\n".join(extra + [directives, ".end"]) + "\n"


@pytest.mark.parametrize("gid", sorted(GATE_FN))
@pytest.mark.parametrize("n", [2, 3, 4])
def test_gate_truth_table(lib, gid, n, tmp_path):
    """Input k toggles every 2**k µs, so the run walks every input combination."""
    period = 2 ** n
    sources = {k + 1: f"PULSE(0 5 {2 ** k}u 1n 1n {2 ** k}u {2 ** (k + 1)}u)" for k in range(n)}
    times = [i + 0.5 for i in range(period)]
    meas = "\n".join(f"meas tran m{i} find v(P{n + 1}) at={t}u" for i, t in enumerate(times))
    out = run(_logic_netlist(lib, f"{gid}{n}", sources,
                             f".tran 10n {period}u\n.control\nrun\n{meas}\n.endc"), tmp_path)
    for i in range(period):
        bits = [(i >> k) & 1 for k in range(n)]
        m = re.search(rf"^m{i}\s*=\s*([-+0-9.e]+)", out, re.M)
        assert m, out
        assert (float(m.group(1)) > 2.5) == GATE_FN[gid](bits), (gid, bits)


def test_d_flip_flop_and_schmitt(lib, tmp_path):
    out = run(_logic_netlist(lib, "dff", {1: "PULSE(0 5 0 1n 1n 10u 20u)", 2: "PULSE(0 5 2u 1n 1n 2u 4u)"},
                             ".tran 10n 40u\n.control\nrun\nmeas tran q1 find v(P3) at=5u\n"
                             "meas tran q2 find v(P3) at=15u\nmeas tran qb find v(P4) at=5u\n.endc"), tmp_path)
    vals = {k: float(v) for k, v in re.findall(r"^(q1|q2|qb)\s*=\s*([-+0-9.e]+)", out, re.M)}
    assert vals["q1"] > 2.5 and vals["q2"] < 2.5 and vals["qb"] < 2.5
    # Schmitt inverter: same input level (2.5 V) reads differently on the way up and down
    out = run(_logic_netlist(lib, "schmitt_inverter", {1: "PWL(0 0 10u 5 20u 0)"},
                             ".tran 10n 20u\n.control\nrun\nmeas tran up find v(P2) at=5u\n"
                             "meas tran dn find v(P2) at=15u\n.endc"), tmp_path)
    vals = {k: float(v) for k, v in re.findall(r"^(up|dn)\s*=\s*([-+0-9.e]+)", out, re.M)}
    assert vals["up"] > 2.5 and vals["dn"] < 2.5


@pytest.mark.parametrize("sid,inverted", [("buffer", False), ("inverter", True)])
def test_buffer_and_inverter(lib, sid, inverted, tmp_path):
    out = run(_logic_netlist(lib, sid, {1: "PULSE(0 5 0 1n 1n 5u 10u)"},
                             ".tran 10n 10u\n.control\nrun\nmeas tran hi find v(P2) at=2u\n"
                             "meas tran lo find v(P2) at=8u\n.endc"), tmp_path)
    vals = {k: float(v) for k, v in re.findall(r"^(hi|lo)\s*=\s*([-+0-9.e]+)", out, re.M)}
    assert (vals["hi"] > 2.5) != inverted and (vals["lo"] > 2.5) == inverted



def test_differential_output_inverter(lib, tmp_path):
    """out is the inverse of in, ~out follows in."""
    out = run(_logic_netlist(lib, "inverter_diff", {1: "PULSE(0 5 0 1n 1n 5u 10u)"},
                             ".tran 10n 10u\n.control\nrun\n"
                             "meas tran o_hi find v(P2) at=2u\nmeas tran o_lo find v(P2) at=8u\n"
                             "meas tran c_hi find v(P3) at=2u\nmeas tran c_lo find v(P3) at=8u\n.endc"), tmp_path)
    vals = {k: float(v) for k, v in re.findall(r"^(o_hi|o_lo|c_hi|c_lo)\s*=\s*([-+0-9.e]+)", out, re.M)}
    assert vals["o_hi"] < 2.5 and vals["o_lo"] > 2.5
    assert vals["c_hi"] > 2.5 and vals["c_lo"] < 2.5

def test_differential_schmitt_buffer(lib, tmp_path):
    """out follows in with hysteresis, ~out is its inverse."""
    out = run(_logic_netlist(lib, "schmitt_buffer_diff", {1: "PWL(0 0 10u 5 20u 0)"},
                             ".tran 10n 20u\n.control\nrun\n"
                             "meas tran o_up find v(P2) at=5u\nmeas tran o_dn find v(P2) at=15u\n"
                             "meas tran c_up find v(P3) at=5u\nmeas tran c_dn find v(P3) at=15u\n.endc"), tmp_path)
    vals = _meas(out, ["o_up", "o_dn", "c_up", "c_dn"])
    # 2.5 V on the way up has not crossed the upper threshold yet; on the way down it has not crossed the lower
    assert vals["o_up"] < 2.5 and vals["o_dn"] > 2.5
    assert vals["c_up"] > 2.5 and vals["c_dn"] < 2.5


def test_differential_opamp_closed_loop(lib, tmp_path):
    """Inverting FDA with 1k/2k on each side: gain -2 differentially, outputs centred on vocm (set to 1.5 V)."""
    text = _logic_netlist(lib, "opamp_diff", {}, "").replace(".end\n", "")
    text = re.sub(r"^R[1-4] P[1-4] 0 1Meg\n", "", text, flags=re.M)
    text = re.sub(r"^(V\S+cm \S+ 0) 0$", r"\1 1.5", text, flags=re.M)  # vocm = 1.5 V
    text += ("Va A 0 DC 0.6\nVb B 0 DC 0.4\n"
             "Ri1 A P2 1k\nRf1 P2 P3 2k\nRi2 B P1 1k\nRf2 P1 P4 2k\n"
             ".op\n.control\nrun\nlet vd = v(P3) - v(P4)\nlet vc = (v(P3) + v(P4)) / 2\n"
             "print vd vc\n.endc\n.end\n")
    out = run(text, tmp_path)
    vals = {k: float(v) for k, v in re.findall(r"^(vd|vc)\s*=\s*([-+0-9.e]+)", out, re.M)}
    assert vals["vd"] == pytest.approx(-0.4, abs=1e-3)
    assert vals["vc"] == pytest.approx(1.5, abs=1e-3)


def test_diode_bridge_rectifies(lib, tmp_path):
    """Either polarity on the AC pins gives a positive DC+ to DC- voltage."""
    text = _logic_netlist(lib, "diode_bridge", {1: "SIN(0 10 1k)"}, "")
    text = text.replace(".end\n", "") + "\n".join([
        "Rac P3 0 1", "Rload P2 P4 1k", "Rref P4 0 1Meg", ".model 1N4007 D",
        ".tran 1u 2m", ".control", "run", "let vdc = v(P2) - v(P4)",
        "meas tran pos find vdc at=0.25m", "meas tran neg find vdc at=0.75m",
        ".endc", ".end"]) + "\n"
    out = run(text, tmp_path)
    vals = {k: float(v) for k, v in re.findall(r"^(pos|neg)\s*=\s*([-+0-9.e]+)", out, re.M)}
    assert vals["pos"] > 8 and vals["neg"] > 8


def _meas(out, names):
    return {k: float(v) for k, v in re.findall(rf"^({'|'.join(names)})\s*=\s*([-+0-9.e]+)", out, re.M)}


AC_LOAD = "V9 P9 0 SIN(0 50 50)\nR9 P9 P1 100\nR0 P2 0 1m\n"


@pytest.mark.parametrize("sid,gate_v,fires", [
    ("scr", 1.5, True), ("scr", 0.9, False),
    ("triac", 1.5, True), ("triac", -1.5, True), ("triac", 0.9, False),
])
def test_thyristor_gate_trigger(lib, sid, gate_v, fires, tmp_path):
    """50 V, 50 Hz through 100 Ω; a 100 µs gate pulse through 10 kΩ at 2 ms and 12 ms.
    1.5 V gives about 90 µA (fires, Igt = 50 µA), 0.9 V about 30 µA (does not)."""
    text = _logic_netlist(lib, sid, {}, "").replace(".end\n", "")
    text = re.sub(r"^R[123] P[123] 0 1Meg\n", "", text, flags=re.M)
    text += AC_LOAD + f"V8 P8 0 PULSE(0 {gate_v} 2m 1u 1u 100u 10m)\nR8 P8 P3 10k\n"
    text += (".tran 10u 20m\n.control\nrun\nmeas tran pre find v(P1) at=1m\n"
             "meas tran pos find v(P1) at=5m\nmeas tran neg find v(P1) at=15m\n.endc\n.end\n")
    vals = _meas(run(text, tmp_path), ["pre", "pos", "neg"])
    assert vals["pre"] > 10  # blocking before the first gate pulse
    assert (abs(vals["pos"]) < 5) == fires  # latched after the pulse ended
    if sid == "scr":
        assert vals["neg"] < -40  # always blocks in reverse
    else:
        assert (abs(vals["neg"]) < 5) == fires


def test_diac_breakover(lib, tmp_path):
    text = _logic_netlist(lib, "diac", {}, "").replace(".end\n", "")
    text = re.sub(r"^R[12] P[12] 0 1Meg\n", "", text, flags=re.M)
    text += AC_LOAD.replace("R9 P9 P1 100", "R9 P9 P1 1k")
    text += (".tran 10u 20m\n.control\nrun\nmeas tran hi max v(P1) from=0 to=10m\n"
             "meas tran lo min v(P1) from=10m to=20m\nmeas tran on find v(P1) at=5m\n.endc\n.end\n")
    vals = _meas(run(text, tmp_path), ["hi", "lo", "on"])
    assert vals["hi"] == pytest.approx(30, abs=1.5) and vals["lo"] == pytest.approx(-30, abs=1.5)
    assert abs(vals["on"]) < 5

