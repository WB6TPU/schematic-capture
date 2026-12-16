"""Generate the built-in symbol library (schemcap/library/*.json).

The JSON files are the source of truth and can be edited by hand. This script
was used to create the starter set consistently and can be re-run to rebuild
it; it overwrites only the files it defines.

    python tools/make_symbols.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "schemcap" / "library"


# -- drawing helpers ----------------------------------------------------------
def r(v: float) -> float:
    v = round(v, 2)
    return int(v) if v == int(v) else v


def L(*pts):
    return {"type": "line", "points": [[r(x), r(y)] for x, y in pts]}


def P(*pts, fill=True):
    return {"type": "poly", "points": [[r(x), r(y)] for x, y in pts], "fill": fill}


def C(cx, cy, rad, fill=False):
    return {"type": "circle", "center": [cx, cy], "r": rad, "fill": fill}


def A(cx, cy, rad, start, span):
    return {"type": "arc", "center": [cx, cy], "r": rad, "start": start, "span": span}


def R(x, y, w, h, fill=False):
    return {"type": "rect", "at": [x, y], "size": [w, h], "fill": fill}


def T(x, y, text, size=9, anchor="c"):
    return {"type": "text", "at": [x, y], "text": text, "size": size, "anchor": anchor}


def arrowhead(tip, frm, length=6.0, width=3.0):
    """Filled triangle with its point at ``tip``, pointing away from ``frm``."""
    dx, dy = tip[0] - frm[0], tip[1] - frm[1]
    n = math.hypot(dx, dy)
    ux, uy = dx / n, dy / n
    bx, by = tip[0] - ux * length, tip[1] - uy * length
    return P(tip, (bx - uy * width, by + ux * width), (bx + uy * width, by - ux * width))


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def pin(n, name, x, y):
    return {"number": n, "name": name, "at": [x, y]}


def prop(key, label, default="", unit="", numeric=False, required=False, show=False, choices=None):
    d = {"key": key, "label": label, "default": default}
    if unit:
        d["unit"] = unit
    if numeric:
        d["numeric"] = True
    if required:
        d["required"] = True
    if show:
        d["show"] = True
    if choices:
        d["choices"] = choices
    return d


SYMBOLS: list[dict] = []


def sym(id, name, category, ref, graphics, pins, props=(), spice=None, label_at=(14, -10), kind=None, desc="", tag=""):
    d = {"id": id, "name": name, "category": category, "refPrefix": ref}
    if kind:
        d["kind"] = kind
    if desc:
        d["description"] = desc
    if tag:
        d["tag"] = tag
    d["labelAt"] = list(label_at)
    d["graphics"] = graphics
    d["pins"] = pins
    d["props"] = list(props)
    d["netlist"] = {"spice": spice} if spice is not None else {}
    SYMBOLS.append(d)


# -- shared bodies --------------------------------------------------------------
def zigzag(y0=-20, y1=20, amp=6, n=6, x=0):
    pts = [(x, y0)]
    for i in range(n):
        y = y0 + (i + 0.5) * (y1 - y0) / n
        pts.append((x + (amp if i % 2 == 0 else -amp), y))
    pts.append((x, y1))
    return L(*pts)


def coil(x, bulge_right=True, y0=-20, turns=4):
    step = (-2 * y0) / turns
    rad = step / 2
    out = []
    for i in range(turns):
        cy = y0 + rad + i * step
        out.append(A(x, cy, rad, 90, -180 if bulge_right else 180))
    return out


TWO_PIN = [pin(1, "1", 0, -30), pin(2, "2", 0, 30)]
SRC_PINS = [pin(1, "+", 0, -40), pin(2, "-", 0, 40)]


def src_body():
    return [L((0, -40), (0, -20)), C(0, 0, 20), L((0, 20), (0, 40))]


def plus_minus(y_plus=-10, y_minus=10, s=5):
    return [L((-s, y_plus), (s, y_plus)), L((0, y_plus - s), (0, y_plus + s)), L((-s, y_minus), (s, y_minus))]


def small_plus(x=9, y=-30):
    return [L((x - 3, y), (x + 3, y)), L((x, y - 3), (x, y + 3))]


def diode_body(extra=()):
    return [L((0, -30), (0, -8)), P((-10, -8), (10, -8), (0, 8)), L((0, 8), (0, 30)), *extra]


# -- passives -------------------------------------------------------------------
sym("resistor", "Resistor", "Passives", "R",
    [L((0, -30), (0, -20)), zigzag(), L((0, 20), (0, 30))], TWO_PIN,
    [prop("value", "Resistance", "1k", "Ω", numeric=True, required=True, show=True)],
    "{refdes} {n1} {n2} {value}")

sym("capacitor", "Capacitor", "Passives", "C",
    [L((0, -30), (0, -4)), L((-12, -4), (12, -4)), L((-12, 4), (12, 4)), L((0, 4), (0, 30))], TWO_PIN,
    [prop("value", "Capacitance", "100n", "F", numeric=True, required=True, show=True),
     prop("ic", "Initial voltage", "", "V", numeric=True)],
    "{refdes} {n1} {n2} {value}[ IC={ic}]")

sym("capacitor_pol", "Capacitor, polarized", "Passives", "C",
    [L((0, -30), (0, -4)), L((-12, -4), (12, -4)), A(0, 20, 16, 55, 70), L((0, 4), (0, 30)), *small_plus(-9, -12)],
    [pin(1, "+", 0, -30), pin(2, "-", 0, 30)],
    [prop("value", "Capacitance", "10u", "F", numeric=True, required=True, show=True),
     prop("ic", "Initial voltage", "", "V", numeric=True)],
    "{refdes} {n1} {n2} {value}[ IC={ic}]")

sym("inductor", "Inductor", "Passives", "L",
    [L((0, -30), (0, -20)), *coil(0), L((0, 20), (0, 30))], TWO_PIN,
    [prop("value", "Inductance", "10u", "H", numeric=True, required=True, show=True),
     prop("ic", "Initial current", "", "A", numeric=True)],
    "{refdes} {n1} {n2} {value}[ IC={ic}]")

sym("potentiometer", "Potentiometer", "Passives", "R",
    [L((0, -30), (0, -20)), zigzag(), L((0, 20), (0, 30)), L((30, 0), (14, 0)), arrowhead((8, 0), (14, 0))],
    [pin(1, "1", 0, -30), pin(2, "2", 0, 30), pin(3, "wiper", 30, 0)],
    [prop("r_top", "Resistance pin 1 to wiper", "5k", "Ω", numeric=True, required=True, show=True),
     prop("r_bottom", "Resistance wiper to pin 2", "5k", "Ω", numeric=True, required=True, show=True)],
    "{refdes}a {n1} {n3} {r_top}\n{refdes}b {n3} {n2} {r_bottom}", label_at=(-14, -10))


def xfmr_body(core=False):
    g = [L((-30, -30), (-10, -30), (-10, -20)), *coil(-10, True), L((-10, 20), (-10, 30), (-30, 30)),
         L((30, -30), (10, -30), (10, -20)), *coil(10, False), L((10, 20), (10, 30), (30, 30)),
         C(-18, -24, 2, True), C(18, -24, 2, True)]
    if core:
        g += [L((-2, -20), (-2, 20)), L((2, -20), (2, 20))]
    return g


XFMR_PINS = [pin(1, "P1", -30, -30), pin(2, "P2", -30, 30), pin(3, "S1", 30, -30), pin(4, "S2", 30, 30)]

sym("transformer", "Transformer (coupled inductors)", "Passives", "T", xfmr_body(), XFMR_PINS,
    [prop("lp", "Primary inductance", "1m", "H", numeric=True, required=True, show=True),
     prop("ls", "Secondary inductance", "1m", "H", numeric=True, required=True, show=True),
     prop("k", "Coupling factor", "0.99", "", numeric=True, required=True)],
    "L{refdes}_p {n1} {n2} {lp}\nL{refdes}_s {n3} {n4} {ls}\nK{refdes} L{refdes}_p L{refdes}_s {k}",
    label_at=(34, -10))

# -- sources ------------------------------------------------------------------------
sym("vdc", "Voltage source, DC", "Sources", "V", [*src_body(), *plus_minus()], SRC_PINS,
    [prop("value", "Voltage", "5", "V", numeric=True, required=True, show=True),
     prop("ac", "AC magnitude", "", "V", numeric=True)],
    "{refdes} {n1} {n2} DC {value}[ AC {ac}]", label_at=(24, -10))

sym("idc", "Current source, DC", "Sources", "I",
    [*src_body(), L((0, -12), (0, 6)), arrowhead((0, 13), (0, 0))],
    [pin(1, "1", 0, -40), pin(2, "2", 0, 40)],
    [prop("value", "Current", "1m", "A", numeric=True, required=True, show=True),
     prop("ac", "AC magnitude", "", "A", numeric=True)],
    "{refdes} {n1} {n2} DC {value}[ AC {ac}]", label_at=(24, -10),
    desc="Current flows through the source from pin 1 to pin 2 (arrow direction).")

sine = L(*[(x, -7 * math.sin(math.pi * x / 12)) for x in range(-12, 13, 2)])
sym("vsin", "Voltage source, sine", "Sources", "V", [*src_body(), sine, *small_plus()], SRC_PINS,
    [prop("offset", "DC offset", "0", "V", numeric=True, required=True),
     prop("amplitude", "Amplitude", "1", "V", numeric=True, required=True, show=True),
     prop("freq", "Frequency", "1k", "Hz", numeric=True, required=True, show=True),
     prop("ac", "AC magnitude", "1", "V", numeric=True)],
    "{refdes} {n1} {n2} SIN({offset} {amplitude} {freq})[ AC {ac}]", label_at=(24, -10))

sym("vpulse", "Voltage source, pulse", "Sources", "V",
    [*src_body(), L((-12, 6), (-6, 6), (-6, -6), (4, -6), (4, 6), (12, 6)), *small_plus()], SRC_PINS,
    [prop("v1", "Initial value", "0", "V", numeric=True, required=True),
     prop("v2", "Pulsed value", "5", "V", numeric=True, required=True, show=True),
     prop("td", "Delay", "0", "s", numeric=True, required=True),
     prop("tr", "Rise time", "1n", "s", numeric=True, required=True),
     prop("tf", "Fall time", "1n", "s", numeric=True, required=True),
     prop("pw", "Pulse width", "0.5m", "s", numeric=True, required=True),
     prop("per", "Period", "1m", "s", numeric=True, required=True, show=True)],
    "{refdes} {n1} {n2} PULSE({v1} {v2} {td} {tr} {tf} {pw} {per})", label_at=(24, -10))

sym("vpwl", "Voltage source, piecewise linear", "Sources", "V",
    [*src_body(), L((-12, 8), (-6, -6), (0, 0), (6, -8), (12, 8)), *small_plus()], SRC_PINS,
    [prop("points", "Time-value pairs", "0 0 1m 1", "", required=True, show=True)],
    "{refdes} {n1} {n2} PWL({points})", label_at=(24, -10))


def controlled(id, name, ref, out_is_voltage, ctrl_is_current, gain_key, gain_label, gain_unit, spice):
    g = [L((0, -40), (0, -20)), P((0, -20), (20, 0), (0, 20), (-20, 0), fill=False), L((0, 20), (0, 40))]
    g += plus_minus(-8, 8, 4) if out_is_voltage else [L((0, -10), (0, 4)), arrowhead((0, 11), (0, 0))]
    g += [L((-40, -20), (-30, -20)), L((-40, 20), (-30, 20))]
    if ctrl_is_current:
        g += [L((-30, -20), (-30, 4)), arrowhead((-30, 12), (-30, 0))]
        g += [L((-30, 12), (-30, 20))]
    else:
        g += [T(-34, -10, "+", 9), T(-34, 12, "−", 9)]
    sym(id, name, "Controlled sources", ref, g,
        [pin(1, "out+", 0, -40), pin(2, "out-", 0, 40), pin(3, "ctrl+", -40, -20), pin(4, "ctrl-", -40, 20)],
        [prop(gain_key, gain_label, "1", gain_unit, numeric=True, required=True, show=True)],
        spice, label_at=(24, -10))


controlled("vcvs", "Voltage-controlled voltage source", "E", True, False, "gain", "Voltage gain", "V/V",
           "{refdes} {n1} {n2} {n3} {n4} {gain}")
controlled("vccs", "Voltage-controlled current source", "G", False, False, "gm", "Transconductance", "S",
           "{refdes} {n1} {n2} {n3} {n4} {gm}")
controlled("cccs", "Current-controlled current source", "F", False, True, "gain", "Current gain", "A/A",
           "V{refdes}_s {n3} {n4} 0\n{refdes} {n1} {n2} V{refdes}_s {gain}")
controlled("ccvs", "Current-controlled voltage source", "H", True, True, "transres", "Transresistance", "Ω",
           "V{refdes}_s {n3} {n4} 0\n{refdes} {n1} {n2} V{refdes}_s {transres}")

# -- semiconductors -----------------------------------------------------------------
D_PINS = [pin(1, "A", 0, -30), pin(2, "K", 0, 30)]


def model_prop(default):
    return prop("model", "Model name", default, required=True, show=True)


sym("diode", "Diode", "Semiconductors", "D", diode_body([L((-10, 8), (10, 8))]), D_PINS,
    [model_prop("1N4148")], "{refdes} {n1} {n2} {model}")
sym("zener", "Zener diode", "Semiconductors", "D",
    diode_body([L((-14, 12), (-10, 8), (10, 8), (14, 4))]), D_PINS,
    [model_prop("1N4733A")], "{refdes} {n1} {n2} {model}")
sym("led", "LED", "Semiconductors", "D",
    diode_body([L((-10, 8), (10, 8)), L((12, -2), (20, -10)), arrowhead((23, -13), (12, -2)),
                L((12, 6), (20, -2)), arrowhead((23, -5), (12, 6))]), D_PINS,
    [model_prop("LED_RED")], "{refdes} {n1} {n2} {model}", label_at=(26, -10))


def bjt(id, name, npn):
    g = [L((-30, 0), (-6, 0)), L((-6, -12), (-6, 12)), C(2, 0, 19)]
    if npn:
        g += [L((-6, -5), (10, -15), (10, -30)), L((-6, 5), (10, 15), (10, 30)),
              arrowhead(lerp((-6, 5), (10, 15), 0.85), (-6, 5))]
        pins = [pin(1, "C", 10, -30), pin(2, "B", -30, 0), pin(3, "E", 10, 30)]
    else:
        g += [L((-6, 5), (10, 15), (10, 30)), L((-6, -5), (10, -15), (10, -30)),
              arrowhead(lerp((10, -15), (-6, -5), 0.75), (10, -15))]
        pins = [pin(1, "C", 10, 30), pin(2, "B", -30, 0), pin(3, "E", 10, -30)]
    sym(id, name, "Semiconductors", "Q", g, pins, [model_prop("2N3904" if npn else "2N3906")],
        "{refdes} {n1} {n2} {n3} {model}", label_at=(26, -10))


bjt("npn", "NPN transistor", True)
bjt("pnp", "PNP transistor", False)


def mosfet(id, name, nch):
    g = [L((-30, 0), (-10, 0)), L((-10, -12), (-10, 12)),
         L((-5, -14), (-5, -6)), L((-5, -4), (-5, 4)), L((-5, 6), (-5, 14)),
         L((-5, -10), (10, -10), (10, -30)), L((-5, 10), (10, 10), (10, 30)), L((-5, 0), (10, 0))]
    if nch:
        g += [L((10, 0), (10, 10)), arrowhead((-4, 0), (6, 0))]
        pins = [pin(1, "D", 10, -30), pin(2, "G", -30, 0), pin(3, "S", 10, 30)]
    else:
        g += [L((10, 0), (10, -10)), arrowhead((9, 0), (-1, 0))]
        pins = [pin(1, "D", 10, 30), pin(2, "G", -30, 0), pin(3, "S", 10, -30)]
    sym(id, name, "Semiconductors", "M", g, pins, [model_prop("2N7000" if nch else "BS250")],
        "{refdes} {n1} {n2} {n3} {n3} {model}", label_at=(18, -10),
        desc="Body is tied to the source.")


mosfet("nmos", "N-channel MOSFET", True)
mosfet("pmos", "P-channel MOSFET", False)


def jfet(id, name, nch):
    g = [L((-6, -14), (-6, 14)), L((-6, -10), (10, -10), (10, -30)), L((-6, 10), (10, 10), (10, 30))]
    if nch:
        g += [L((-30, 0), (-12, 0)), arrowhead((-6, 0), (-12, 0))]
    else:
        g += [L((-30, 0), (-6, 0)), arrowhead((-24, 0), (-14, 0))]
    sym(id, name, "Semiconductors", "J", g,
        [pin(1, "D", 10, -30), pin(2, "G", -30, 0), pin(3, "S", 10, 30)],
        [model_prop("2N5457" if nch else "2N5460")], "{refdes} {n1} {n2} {n3} {model}", label_at=(18, -10))


jfet("njf", "N-channel JFET", True)
jfet("pjf", "P-channel JFET", False)

# -- other ------------------------------------------------------------------------------
sym("opamp", "Op-amp (ideal)", "Other", "U",
    [P((-25, -35), (-25, 35), (30, 0), fill=False), L((-40, -20), (-25, -20)), L((-40, 20), (-25, 20)),
     L((30, 0), (40, 0)), T(-18, -20, "−", 11), T(-18, 20, "+", 11)],
    [pin(1, "+", -40, 20), pin(2, "-", -40, -20), pin(3, "out", 40, 0)],
    [prop("gain", "Open-loop gain", "1e6", "V/V", numeric=True, required=True)],
    "E{refdes} {n3} 0 {n1} {n2} {gain}", label_at=(10, -30),
    desc="Ideal voltage-controlled amplifier; output is referenced to ground.")

sym("switch", "Switch", "Other", "S",
    [L((0, -30), (0, -10)), C(0, -10, 2, True), L((0, -10), (12, 8)), C(0, 10, 2, True), L((0, 10), (0, 30))],
    TWO_PIN,
    [prop("state", "State", "closed", choices=["closed", "open"], required=True, show=True),
     prop("ron", "On resistance", "1m", "Ω", numeric=True, required=True),
     prop("roff", "Off resistance", "1G", "Ω", numeric=True, required=True)],
    {"by": "state", "closed": "R{refdes} {n1} {n2} {ron}", "open": "R{refdes} {n1} {n2} {roff}"})

sym("ground", "Ground", "Other", "#GND",
    [L((0, 0), (0, 10)), L((-12, 10), (12, 10)), L((-7, 15), (7, 15)), L((-2, 20), (2, 20))],
    [pin(1, "GND", 0, 0)], [], kind="ground")

sym("power", "Power rail", "Other", "#PWR",
    [L((0, 0), (0, -10)), L((-10, -10), (10, -10))],
    [pin(1, "1", 0, 0)], [prop("net", "Net name", "VCC", required=True, show=True)],
    kind="label", label_at=(0, -16), desc="Connects to every other point with the same net name.")

sym("netlabel", "Net label", "Other", "#LBL",
    [C(0, 0, 2, True)],
    [pin(1, "1", 0, 0)], [prop("net", "Net name", "OUT", required=True, show=True)],
    kind="label", label_at=(4, 0), desc="Gives a net a name; same-named labels are connected.")

# -- RF ---------------------------------------------------------------------------------------
sym("rfport", "RF port", "RF", "P", [*src_body(), sine, *small_plus()],
    [pin(1, "RF", 0, -40), pin(2, "ref", 0, 40)],
    [prop("num", "Port number", "1", required=True, show=True),
     prop("z0", "Reference impedance", "50", "Ω", numeric=True, required=True, show=True),
     prop("ac", "AC magnitude", "1", "V", numeric=True)],
    "R{refdes} {n1} {refdes}_s {z0}\nV{refdes} {refdes}_s {n2}[ AC {ac}]", label_at=(24, -10),
    desc="Source and termination with reference impedance Z0, for S-parameter analysis.")

FOUR = [pin(1, "in", -40, -10), pin(2, "in_ref", -40, 10), pin(3, "out", 40, -10), pin(4, "out_ref", 40, 10)]

sym("tline", "Transmission line (ideal)", "RF", "TL",
    [L((-20, -6), (20, -6)), L((-20, 6), (20, 6)), C(-20, 0, 6), A(20, 0, 6, 90, -180),
     L((-40, -10), (-30, -10), (-30, 0), (-20, 0)), L((-40, 10), (-20, 10), (-20, 6)),
     L((40, -10), (32, -10), (32, 0), (26, 0)), L((40, 10), (20, 10), (20, 6))],
    FOUR,
    [prop("z0", "Characteristic impedance", "50", "Ω", numeric=True, required=True, show=True),
     prop("td", "Delay", "1n", "s", numeric=True, required=True, show=True)],
    "{refdes} {n1} {n2} {n3} {n4} Z0={z0} TD={td}", label_at=(0, -22))

sym("microstrip", "Microstrip line", "RF", "TL",
    [L((-40, 0), (-20, 0)), R(-20, -5, 40, 10, True), L((20, 0), (40, 0))],
    [pin(1, "1", -40, 0), pin(2, "2", 40, 0)],
    [prop("w", "Width", "3m", "m", numeric=True, required=True, show=True),
     prop("l", "Length", "10m", "m", numeric=True, required=True, show=True),
     prop("er", "Substrate permittivity", "4.4", "", numeric=True, required=True),
     prop("h", "Substrate height", "1.6m", "m", numeric=True, required=True)],
    None, label_at=(0, -22), desc="Physical microstrip; for the custom solver (no SPICE line).")

sym("stub_open", "Stub, open", "RF", "TL",
    [L((-40, 0), (-20, 0)), R(-20, -6, 40, 12)],
    [pin(1, "1", -40, 0)],
    [prop("z0", "Characteristic impedance", "50", "Ω", numeric=True, required=True, show=True),
     prop("td", "Delay", "1n", "s", numeric=True, required=True, show=True)],
    "{refdes} {n1} 0 {refdes}_o 0 Z0={z0} TD={td}\nR{refdes}_o {refdes}_o 0 1G", label_at=(0, -22),
    desc="Ideal open-circuited stub, referenced to ground.")

sym("stub_short", "Stub, shorted", "RF", "TL",
    [L((-40, 0), (-20, 0)), R(-20, -6, 40, 12), L((20, 0), (30, 0)),
     L((30, -8), (30, 8)), L((34, -5), (34, 5)), L((38, -2), (38, 2))],
    [pin(1, "1", -40, 0)],
    [prop("z0", "Characteristic impedance", "50", "Ω", numeric=True, required=True, show=True),
     prop("td", "Delay", "1n", "s", numeric=True, required=True, show=True)],
    "{refdes} {n1} 0 0 0 Z0={z0} TD={td}", label_at=(0, -22),
    desc="Ideal short-circuited stub, referenced to ground.")

sym("coupled_lines", "Coupled line pair", "RF", "TL",
    [R(-20, -14, 40, 8, True), R(-20, 6, 40, 8, True),
     L((-40, -10), (-20, -10)), L((20, -10), (40, -10)), L((-40, 10), (-20, 10)), L((20, 10), (40, 10))],
    [pin(1, "1", -40, -10), pin(2, "2", 40, -10), pin(3, "3", -40, 10), pin(4, "4", 40, 10)],
    [prop("z0e", "Even-mode impedance", "60", "Ω", numeric=True, required=True, show=True),
     prop("z0o", "Odd-mode impedance", "40", "Ω", numeric=True, required=True, show=True),
     prop("length", "Electrical length", "90", "deg", numeric=True, required=True),
     prop("freq", "At frequency", "1G", "Hz", numeric=True, required=True)],
    None, label_at=(0, -22), desc="For the custom solver (no SPICE line).")

sym("crystal", "Quartz crystal", "RF", "Y",
    [L((0, -30), (0, -10)), L((-12, -10), (12, -10)), R(-8, -6, 16, 12), L((-12, 10), (12, 10)), L((0, 10), (0, 30))],
    TWO_PIN,
    [prop("rm", "Motional resistance", "10", "Ω", numeric=True, required=True),
     prop("lm", "Motional inductance", "10m", "H", numeric=True, required=True),
     prop("cm", "Motional capacitance", "25f", "F", numeric=True, required=True),
     prop("cp", "Shunt capacitance", "5p", "F", numeric=True, required=True),
     prop("freq", "Nominal frequency (label only)", "10Meg", "Hz", numeric=True, show=True)],
    "R{refdes}_m {n1} {refdes}_a {rm}\nL{refdes}_m {refdes}_a {refdes}_b {lm}\n"
    "C{refdes}_m {refdes}_b {n2} {cm}\nC{refdes}_p {n1} {n2} {cp}",
    desc="Butterworth-Van Dyke model: series R-L-C with a shunt C.")

sym("varactor", "Varactor diode", "RF", "D",
    [L((0, -30), (0, -8)), P((-10, -8), (10, -8), (0, 8)), L((-10, 8), (10, 8)), L((-10, 13), (10, 13)), L((0, 13), (0, 30))],
    D_PINS, [model_prop("BB131")], "{refdes} {n1} {n2} {model}")

sym("pin_diode", "PIN diode", "RF", "D",
    diode_body([L((-10, 8), (10, 8))]), D_PINS,
    [model_prop("BAP64")], "{refdes} {n1} {n2} {model}", tag="PIN")

sym("ideal_xfmr", "Ideal transformer", "RF", "T", xfmr_body(core=True), XFMR_PINS,
    [prop("n", "Turns ratio (secondary/primary)", "1", "", numeric=True, required=True, show=True)],
    None, label_at=(34, -10), desc="For the custom solver (no SPICE line).")

sym("balun", "Balun", "RF", "T", xfmr_body(core=True), XFMR_PINS,
    [prop("n", "Impedance ratio", "1", "", numeric=True, required=True, show=True)],
    None, label_at=(34, -10), desc="Unbalanced (P1/P2) to balanced (S1/S2). For the custom solver.", tag="BALUN")


def block(text):
    return [R(-20, -14, 40, 28), T(0, 0, text, 9), L((-40, 0), (-20, 0)), L((20, 0), (40, 0)), L((0, 14), (0, 30))]


TWO_PORT = [pin(1, "1", -40, 0), pin(2, "2", 40, 0), pin(3, "gnd", 0, 30)]

sym("attenuator", "Attenuator", "RF", "AT", block("ATT"), TWO_PORT,
    [prop("db", "Attenuation", "6", "dB", numeric=True, required=True, show=True),
     prop("z0", "Impedance", "50", "Ω", numeric=True, required=True),
     prop("topology", "Topology", "pi", choices=["pi", "T"])],
    None, label_at=(0, -22), desc="Matched resistive attenuator. For the custom solver.")

sym("coupler", "Directional coupler", "RF", "DC",
    [R(-20, -20, 40, 40), L((-20, -10), (20, -10)), L((-12, 8), (12, 8)),
     L((-40, -10), (-20, -10)), L((20, -10), (40, -10)), L((-40, 10), (-20, 10)), L((20, 10), (40, 10))],
    [pin(1, "in", -40, -10), pin(2, "thru", 40, -10), pin(3, "cpl", 40, 10), pin(4, "iso", -40, 10)],
    [prop("coupling", "Coupling", "20", "dB", numeric=True, required=True, show=True),
     prop("directivity", "Directivity", "30", "dB", numeric=True, required=True),
     prop("z0", "Impedance", "50", "Ω", numeric=True, required=True)],
    None, label_at=(0, -28), desc="For the custom solver (no SPICE line).")

# -- S-parameter blocks ---------------------------------------------------------------
def sparam_block(n: int) -> None:
    """N-port Touchstone block. Odd ports down the left, even ports down the
    right (1 and 2 on the top row), common reference pin at the bottom.
    The 2-port keeps its original compact shape and pin numbers."""
    rows = (n + 1) // 2
    half_h = (rows - 1) * 10 + 14
    gnd_y = -(-(half_h + 10) // 10) * 10  # next grid line below the box, with a lead
    half_w = 20 if n <= 2 else 30
    pin_x = half_w + 20
    g = [R(-half_w, -half_h, 2 * half_w, 2 * half_h), T(0, 0 if n <= 2 else -half_h + 10, f"S{n}P", 9),
         L((0, half_h), (0, gnd_y))]
    pins = []
    for k in range(1, n + 1):
        row = (k - 1) // 2
        y = int((row - (rows - 1) / 2) * 20)
        left = k % 2 == 1
        x = -pin_x if left else pin_x
        edge = -half_w if left else half_w
        g.append(L((x, y), (edge, y)))
        if n > 2:
            g.append(T(edge + (4 if left else -4), y, str(k), 7, "l" if left else "r"))
        pins.append(pin(k, str(k), x, y))
    pins.append(pin(n + 1, "gnd", 0, gnd_y))
    sym(f"sparam{n}", f"S-parameter {n}-port", "S-Parameters", "SP", g, pins,
        [prop("file", f"Touchstone file (.s{n}p)", "", required=True, show=True),
         prop("z0", "Reference impedance", "50", "Ω", numeric=True, required=True)],
        None, label_at=(0, -22),
        desc=f"Data-defined {n}-port from a Touchstone .s{n}p file; pin {n + 1} is the common "
             "reference. For the custom solver (no SPICE line).")


for _n in range(1, 9):
    sparam_block(_n)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    ids = set()
    for d in SYMBOLS:
        assert d["id"] not in ids, d["id"]
        ids.add(d["id"])
        with open(OUT / f"{d['id']}.json", "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    print(f"wrote {len(SYMBOLS)} symbols to {OUT}")


if __name__ == "__main__":
    main()
