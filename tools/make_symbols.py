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


def pin(n, name, x, y, needed_when=None):
    d = {"number": n, "name": name, "at": [x, y]}
    if needed_when:
        d["neededWhen"] = needed_when
    return d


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


def sym(id, name, category, ref, graphics, pins, props=(), spice=None, label_at=(14, -10), kind=None, desc="", tag="",
        pinless=False, sim_type=None):
    d = {"id": id, "name": name, "category": category, "refPrefix": ref}
    if kind:
        d["kind"] = kind
    if pinless:
        d["pinless"] = True
    if desc:
        d["description"] = desc
    if tag:
        d["tag"] = tag
    d["labelAt"] = list(label_at)
    d["graphics"] = graphics
    d["pins"] = pins
    d["props"] = list(props)
    d["netlist"] = {"spice": spice} if spice is not None else {}
    if sim_type:
        d["netlist"]["type"] = sim_type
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
     prop("amplitude", "Amplitude (peak)", "1", "V", numeric=True, required=True, show=True),
     prop("power", "Power (RF simulator; overrides amplitude)", "", "dBm", numeric=True),
     prop("freq", "Frequency", "1k", "Hz", numeric=True, required=True, show=True),
     prop("phase", "Phase", "0", "deg", numeric=True),
     prop("ac", "AC magnitude", "1", "V", numeric=True)],
    "{refdes} {n1} {n2} SIN({offset} {amplitude} {freq}[ 0 0 {phase}])[ AC {ac}]", label_at=(24, -10),
    desc="Sine (CW) source. The RF system simulator uses power in dBm when it is set and the peak amplitude"
         " otherwise; SPICE always uses the amplitude. As a message source, set the amplitude in volts.")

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


# Thyristors. SPICE has no thyristor element, so each one expands to the
# classic two-transistor latch (PNP + NPN) with its own .model lines. The
# gate-cathode resistor sets the trigger current: the NPN turns on once the
# gate current develops about 0.65 V across it.
THY_MODELS = (".model {refdes}_pnp PNP(BF=1 CJE=5p CJC=5p RB=10)\n"
              ".model {refdes}_npn NPN(BF=100 CJE=5p CJC=5p RB=10)\n"
              ".model {refdes}_d D(CJO=5p RS=1)")


def latch(tag, anode, cathode, gate, igt=None):
    """Two-transistor SCR from ``anode`` to ``cathode`` with internal gate node
    ``gate``. ``igt`` names the trigger-current property; without it the gate
    resistor is a fixed 1k."""
    if igt:  # conductance igt/0.65 V, written as a B source so no expression braces are needed
        rgk = f"B{{refdes}}_k{tag} {gate} {cathode} I=V({gate},{cathode})*{{{igt}}}/0.65"
    else:
        rgk = f"R{{refdes}}_k{tag} {gate} {cathode} 1k"
    return (f"Q{{refdes}}_p{tag} {gate} {{refdes}}_b{tag} {anode} {{refdes}}_pnp\n"
            f"Q{{refdes}}_n{tag} {{refdes}}_b{tag} {gate} {cathode} {{refdes}}_npn\n"
            f"{rgk}\n")


def thyristor_body(gate_end=None):
    """Two opposite triangles between two bars (diac/triac), optional gate lead
    from pin (-30, 20) to ``gate_end`` on the lower bar."""
    g = [L((0, -30), (0, -7)), L((-20, -7), (20, -7)), L((-20, 7), (20, 7)), L((0, 7), (0, 30)),
         P((-20, -7), (0, -7), (-10, 7)), P((0, 7), (20, 7), (10, -7))]
    if gate_end:
        g.append(L((-30, 20), (-18, 20), gate_end))
    return g


sym("scr", "SCR (thyristor)", "Semiconductors", "D",
    diode_body([L((-10, 8), (10, 8)), L((-30, 20), (-10, 20), (-3, 8))]),
    [pin(1, "A", 0, -30), pin(2, "K", 0, 30), pin(3, "G", -30, 20)],
    [prop("Igt", "Gate trigger current", "50u", "A", numeric=True, required=True, show=True)],
    latch("", "{n1}", "{n2}", "{refdes}_g", "Igt")
    + "R{refdes}_g {n3} {refdes}_g 10\n" + THY_MODELS,
    desc="Silicon controlled rectifier. Conducts from anode to cathode once the gate current reaches "
         "Igt and stays on until the anode current falls to about zero. Simulates in ngspice as a "
         "two-transistor model.")

sym("diac", "Diac", "Semiconductors", "D", thyristor_body(),
    [pin(1, "MT2", 0, -30), pin(2, "MT1", 0, 30)],
    [prop("Vbo", "Breakover voltage", "30", "V", numeric=True, required=True, show=True)],
    latch("1", "{n1}", "{n2}", "{refdes}_g1") + latch("2", "{n2}", "{n1}", "{refdes}_g2")
    # zener (BV = Vbo) -> 1.4 V offset -> blocking diode into each latch's gate, so the
    # latch fires at Vbo: the offset cancels the blocking diode and gate junction drops.
    + "".join(f"D{{refdes}}_z{k} {{refdes}}_m{k} {a} {{refdes}}_z\n"
              f"V{{refdes}}_o{k} {{refdes}}_x{k} {{refdes}}_m{k} 1.4\n"
              f"D{{refdes}}_b{k} {{refdes}}_x{k} {{refdes}}_g{k} {{refdes}}_d\n"
              for k, a in (("1", "{n1}"), ("2", "{n2}")))
    + THY_MODELS + "\n.model {refdes}_z D(BV={Vbo} CJO=5p RS=1)",
    desc="Bidirectional trigger diode. Blocks until the voltage across it reaches Vbo in either "
         "direction, then switches on until the current falls to about zero. Simulates in ngspice "
         "as two antiparallel two-transistor latches fired by zener diodes.")

sym("triac", "Triac", "Semiconductors", "D", thyristor_body((-13, 7)),
    [pin(1, "MT2", 0, -30), pin(2, "MT1", 0, 30), pin(3, "G", -30, 20)],
    [prop("Igt", "Gate trigger current", "50u", "A", numeric=True, required=True, show=True)],
    latch("1", "{n1}", "{n2}", "{refdes}_g1", "Igt") + latch("2", "{n2}", "{n1}", "{refdes}_g2", "Igt")
    + "V{refdes}_s {n3} {refdes}_gi 0\n"
      "D{refdes}_g1 {refdes}_gi {n2} {refdes}_d\nD{refdes}_g2 {n2} {refdes}_gi {refdes}_d\n"
      "B{refdes}_1 {n2} {refdes}_g1 I=abs(i(V{refdes}_s))\n"
      "B{refdes}_2 {n1} {refdes}_g2 I=abs(i(V{refdes}_s))\n" + THY_MODELS,
    desc="Bidirectional thyristor. Conducts in either direction between MT2 and MT1 once the gate "
         "current (either polarity, relative to MT1) reaches Igt, and stays on until the current "
         "falls to about zero. Simulates in ngspice as two antiparallel two-transistor latches.")


def bridge_diode(anode, cathode, half_len=5.0, half_w=6.0):
    """Filled diode triangle plus bar centred on the edge from anode to cathode."""
    mx, my = (anode[0] + cathode[0]) / 2, (anode[1] + cathode[1]) / 2
    dx, dy = cathode[0] - anode[0], cathode[1] - anode[1]
    n = math.hypot(dx, dy)
    ux, uy, vx, vy = dx / n, dy / n, -dy / n, dx / n
    bx, by = mx - ux * half_len, my - uy * half_len
    tx, ty = mx + ux * half_len, my + uy * half_len
    return [P((bx + vx * half_w, by + vy * half_w), (bx - vx * half_w, by - vy * half_w), (tx, ty)),
            L((tx + vx * half_w, ty + vy * half_w), (tx - vx * half_w, ty - vy * half_w))]


# Diamond: AC on the top and bottom corners, DC+ on the right, DC- on the left.
_TOP, _RIGHT, _BOT, _LEFT = (0, -30), (30, 0), (0, 30), (-30, 0)
sym("diode_bridge", "Diode bridge", "Semiconductors", "BR",
    [L(_LEFT, _TOP, _RIGHT, _BOT, _LEFT),
     L((0, -40), _TOP), L((40, 0), _RIGHT), L((0, 40), _BOT), L((-40, 0), _LEFT),
     *bridge_diode(_TOP, _RIGHT), *bridge_diode(_LEFT, _TOP),
     *bridge_diode(_LEFT, _BOT), *bridge_diode(_BOT, _RIGHT),
     T(36, -8, "+", 9), T(-36, -8, "\u2212", 9)],
    [pin(1, "AC1", 0, -40), pin(2, "+", 40, 0), pin(3, "AC2", 0, 40), pin(4, "-", -40, 0)],
    [model_prop("1N4007")],
    "D{refdes}_1 {n1} {n2} {model}\nD{refdes}_2 {n4} {n3} {model}\n"
    "D{refdes}_3 {n4} {n1} {model}\nD{refdes}_4 {n3} {n2} {model}",
    label_at=(14, -10), desc="Full-wave bridge of four diodes sharing one model. AC on pins 1 and 3 "
                             "(top and bottom), DC+ on pin 2 (right), DC- on pin 4 (left).")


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

# Fully differential op-amp: the usual triangle with two outputs on the sloped
# edges. out+ sits on the same side as the inverting input, so feedback runs
# straight across each half. Half the input difference drives each output,
# around a common-mode level set by the "vocm" property.
_FDA_X = 30 - 55 * 10 / 35  # sloped edge at y = +-10
sym("opamp_diff", "Op-amp, differential output", "Other", "U",
    [P((-25, -35), (-25, 35), (30, 0), fill=False), L((-40, -20), (-25, -20)), L((-40, 20), (-25, 20)),
     L((r(_FDA_X), -10), (40, -10)), L((r(_FDA_X), 10), (40, 10)),
     T(-18, -20, "−", 11), T(-18, 20, "+", 11), T(6, -10, "+", 9), T(6, 10, "−", 9)],
    [pin(1, "+", -40, 20), pin(2, "-", -40, -20), pin(3, "out+", 40, -10), pin(4, "out-", 40, 10)],
    [prop("gain", "Open-loop gain (differential)", "1e6", "V/V", numeric=True, required=True),
     prop("vocm", "Output common-mode voltage", "0", "V", numeric=True, required=True)],
    "E{refdes}h {refdes}_h 0 {n1} {n2} 0.5\n"
    "V{refdes}cm {refdes}_cm 0 {vocm}\n"
    "E{refdes}p {n3} {refdes}_cm {refdes}_h 0 {gain}\n"
    "E{refdes}n {refdes}_cm {n4} {refdes}_h 0 {gain}",
    label_at=(10, -30),
    desc="Ideal fully differential amplifier: out+ minus out- is the gain times (+ minus -), "
         "centred on the output common-mode voltage (referenced to ground).")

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

sym("microstrip", "Microstrip line", "Microstrip", "TL",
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
    return [R(-20, -14, 40, 28), T(0, 0, text, 9), L((-40, 0), (-20, 0)), L((20, 0), (40, 0))]


sym("attenuator", "Attenuator", "RF", "AT", block("ATT"), [pin(1, "in", -40, 0), pin(2, "out", 40, 0)],
    [prop("db", "Attenuation", "6", "dB", numeric=True, required=True, show=True),
     prop("z0", "Impedance", "50", "Ω", numeric=True, required=True),
     prop("topology", "Topology", "pi", choices=["pi", "T"])],
    None, label_at=(0, -22),
    desc="Matched resistive attenuator (noise figure equals the loss). Two-port referenced to ground."
         " For the RF system simulator (no SPICE line).")

sym("coupler", "Directional coupler", "RF", "DC",
    [R(-20, -20, 40, 40), L((-20, -10), (20, -10)), L((-12, 8), (12, 8)),
     L((-40, -10), (-20, -10)), L((20, -10), (40, -10)), L((-40, 10), (-20, 10)), L((20, 10), (40, 10))],
    [pin(1, "in", -40, -10), pin(2, "thru", 40, -10), pin(3, "cpl", 40, 10), pin(4, "iso", -40, 10)],
    [prop("coupling", "Coupling", "20", "dB", numeric=True, required=True, show=True),
     prop("directivity", "Directivity", "30", "dB", numeric=True, required=True),
     prop("z0", "Impedance", "50", "Ω", numeric=True, required=True)],
    None, label_at=(0, -28), desc="For the custom solver (no SPICE line).")

# -- mixers (behavioural, for the custom solver) ----------------------------------------
# Circle with an X; RF enters on the left, IF leaves on the right and the LO
# comes in from below with an arrow, as in the usual block-diagram symbol. A
# differential port has two leads 20 apart, marked + and −.
MIX_R = 20


def _mix_port(port, diff):
    """Leads, labels and pins for one mixer port ("RF" left, "IF" right, "LO" bottom)."""
    g, pins = [], []
    offs = (-10, 10) if diff else (0,)
    names = (f"{port}+", f"{port}-") if diff else (port,)
    for off, name in zip(offs, names, strict=True):
        edge = math.sqrt(MIX_R ** 2 - off ** 2)
        if port == "LO":
            g.append(L((off, 40), (off, edge)))
            g.append(arrowhead((off, edge), (off, 40), 5, 2.5))
            pins.append(pin(0, name, off, 40))
        else:
            sx = -1 if port == "RF" else 1
            g.append(L((sx * 40, off), (sx * edge, off)))
            pins.append(pin(0, name, sx * 40, off))
    if port == "LO":
        g.append(T(-14 if diff else -4, 32, "LO", 8, "r"))
        if diff:
            g += [T(-4, 31, "+", 7), T(4, 31, "−", 7)]
    else:
        sx = -1 if port == "RF" else 1
        g.append(T(sx * 30, -16 if diff else -7, port, 8))
        if diff:
            g += [T(sx * 25, -3, "+", 7), T(sx * 25, 4, "−", 7)]
    return g, pins


def mixer(id, name, diff_ports, desc):
    g = [C(0, 0, MIX_R), L((-14.14, -14.14), (14.14, 14.14)), L((-14.14, 14.14), (14.14, -14.14))]
    pins = []
    for port in ("RF", "LO", "IF"):
        pg, pp = _mix_port(port, port in diff_ports)
        g += pg
        pins += pp
    for n, p in enumerate(pins, 1):
        p["number"] = n
        if not diff_ports:
            # The RF system simulator names a block's input "in" and output
            # "out", and the LO "lo". The drawing keeps the RF/LO/IF labels.
            p["name"] = {"RF": "in", "LO": "lo", "IF": "out"}[p["name"]]
    sym(id, name, "RF", "MX", g, pins,
        [prop("gain", "Conversion gain", "-6", "dB", numeric=True, required=True, show=True),
         prop("nf", "Noise figure (SSB)", "6", "dB", numeric=True, required=True),
         prop("plo", "LO drive level", "7", "dBm", numeric=True),
         prop("iip3", "Input IP3", "15", "dBm", numeric=True),
         prop("iip2", "Input IP2", "50", "dBm", numeric=True),
         prop("lo_order", "Highest LO harmonic modelled", "3", numeric=True),
         prop("lo_rf", "LO-RF isolation", "40", "dB", numeric=True),
         prop("lo_if", "LO-IF isolation", "35", "dB", numeric=True),
         prop("rf_if", "RF-IF isolation", "30", "dB", numeric=True),
         prop("z0", "Port impedance", "50", "Ω", numeric=True, required=True)],
        None, label_at=(0, -28),
        desc=desc + " Ports are referenced to ground (single-ended) or to each other (differential)."
             " For the custom solver (no SPICE line).")


mixer("mixer", "Mixer", (), "Mixer, single-ended RF, LO and IF.")
mixer("mixer_diff", "Mixer, differential", ("RF", "LO", "IF"), "Mixer, differential RF, LO and IF.")
mixer("mixer_diff_lo", "Mixer, differential LO", ("LO",), "Mixer with a differential LO; RF and IF single-ended.")
mixer("mixer_diff_if", "Mixer, differential IF", ("IF",), "Mixer with a differential IF; RF and LO single-ended.")
mixer("mixer_diff_rf", "Mixer, differential RF", ("RF",), "Mixer with a differential RF; LO and IF single-ended.")


# -- RF amplifiers (behavioural, for the custom solver) ---------------------------------
# A triangle pointing right. A single-ended port has one lead on the centre
# line; a differential port has two leads 20 apart, marked + (top) and −.
def rf_amp(id, name, diff_in, diff_out, desc):
    g = [P((-20, -25), (-20, 25), (30, 0), fill=False)]
    pins = []
    if diff_in:
        g += [L((-40, -10), (-20, -10)), L((-40, 10), (-20, 10)), T(-14, -10, "+", 7), T(-14, 10, "−", 7)]
        pins += [pin(0, "in+", -40, -10), pin(0, "in-", -40, 10)]
    else:
        g.append(L((-40, 0), (-20, 0)))
        pins.append(pin(0, "in", -40, 0))
    if diff_out:
        edge = r(30 - 50 * 10 / 25)  # sloped edge at y = +-10
        g += [L((edge, -10), (40, -10)), L((edge, 10), (40, 10)), T(1, -10, "+", 7), T(1, 10, "−", 7)]
        pins += [pin(0, "out+", 40, -10), pin(0, "out-", 40, 10)]
    else:
        g.append(L((30, 0), (40, 0)))
        pins.append(pin(0, "out", 40, 0))
    for n, p in enumerate(pins, 1):
        p["number"] = n
    sym(id, name, "RF", "A", g, pins,
        [prop("gain", "Gain", "20", "dB", numeric=True, required=True, show=True),
         prop("nf", "Noise figure", "3", "dB", numeric=True, required=True),
         prop("op1db", "Output P1dB", "15", "dBm", numeric=True),
         prop("oip3", "Output IP3", "25", "dBm", numeric=True),
         prop("oip2", "Output IP2", "50", "dBm", numeric=True),
         prop("isolation", "Reverse isolation", "30", "dB", numeric=True),
         prop("z0", "Port impedance", "50", "Ω", numeric=True, required=True)],
        None, label_at=(0, -32),
        desc=desc + " Ports are referenced to ground (single-ended) or to each other (differential)."
             " For the custom solver (no SPICE line).")


rf_amp("rf_amp", "RF amplifier", False, False, "RF amplifier, single-ended input and output.")
rf_amp("rf_amp_diff_out", "RF amplifier, differential output", False, True,
       "RF amplifier, single-ended input, differential output.")
rf_amp("rf_amp_diff_in", "RF amplifier, differential input", True, False,
       "RF amplifier, differential input, single-ended output.")
rf_amp("rf_amp_diff", "RF amplifier, differential", True, True, "RF amplifier, differential input and output.")


# -- filter blocks (behavioural, for the custom solver) --------------------------------
# Three stacked sine waves stand for high, middle and low frequencies (top to
# bottom); a slash through a wave marks a band the filter stops.
def tilde(y, half_w=11, amp=3, steps=16):
    pts = [(-half_w + 2 * half_w * k / steps, y - amp * math.sin(2 * math.pi * k / steps)) for k in range(steps + 1)]
    return {"type": "poly", "points": [[r(x), r(yy)] for x, yy in pts], "fill": False}


def filter_block(stopped):
    g = [R(-20, -20, 40, 40), L((-40, 0), (-20, 0)), L((20, 0), (40, 0))]
    for y, stop in zip((-10, 0, 10), stopped, strict=True):
        g.append(tilde(y))
        if stop:
            g.append(L((-5, y + 6), (5, y - 6)))
    return g


def filter_props(f0_label, band):
    ps = [prop("f0", f0_label, "1G", "Hz", numeric=True, required=True, show=True)]
    if band:
        ps.append(prop("bw", "Bandwidth", "100Meg", "Hz", numeric=True, required=True, show=True))
    ps += [prop("order", "Filter order", "3", numeric=True, required=True),
           prop("type", "Response", "Butterworth", choices=["Butterworth", "Chebyshev", "Bessel", "elliptic"]),
           prop("ripple", "Passband ripple (Chebyshev, elliptic)", "0.5", "dB", numeric=True),
           prop("stopband", "Stopband attenuation (elliptic)", "40", "dB", numeric=True),
           prop("z0", "Reference impedance", "50", "Ω", numeric=True, required=True)]
    return ps


FILTER_PINS = [pin(1, "in", -40, 0), pin(2, "out", 40, 0)]
FILTER_DESC = " Ideal two-port referenced to ground. For the custom solver (no SPICE line)."

sym("lpf", "Lowpass filter", "Filters", "X", filter_block((True, True, False)), FILTER_PINS,
    filter_props("-3 dB cut-off frequency", False), None, label_at=(0, -28),
    desc="Lowpass filter block." + FILTER_DESC)
sym("hpf", "Highpass filter", "Filters", "X", filter_block((False, True, True)), FILTER_PINS,
    filter_props("-3 dB cut-off frequency", False), None, label_at=(0, -28),
    desc="Highpass filter block." + FILTER_DESC)
sym("bpf", "Bandpass filter", "Filters", "X", filter_block((True, False, True)), FILTER_PINS,
    filter_props("Centre frequency", True), None, label_at=(0, -28),
    desc="Bandpass filter block; bandwidth is between the -3 dB points." + FILTER_DESC)
sym("bsf", "Bandstop filter", "Filters", "X", filter_block((False, True, False)), FILTER_PINS,
    filter_props("Centre frequency", True), None, label_at=(0, -28),
    desc="Bandstop (notch) filter block; bandwidth is between the -3 dB points." + FILTER_DESC)

# -- system blocks (signal flow, for a future system simulator) ----------------------
# Small boxes with leads on a 30-unit body: inputs on the left, outputs on the
# right. Blocks that combine signals (IQ modulator, BER meter, math) have a
# pointed output side. No ground pin and no SPICE line.
SYS_DESC = " Signal-flow block for the system simulator (no SPICE line)."
SYS_IN, SYS_OUT = pin(1, "in", -30, 0), pin(2, "out", 30, 0)


def sys_box(*inner, ins=(0,), outs=(0,), half=15):
    g = [R(-half, -half, 2 * half, 2 * half)]
    g += [L((-30, y), (-half, y)) for y in ins]
    g += [L((half, y), (30, y)) for y in outs]
    return g + list(inner)


def sys_arrow(*inner):
    """Two inputs (y = -10, 10), pointed right side, one output."""
    g = [P((-15, -15), (6, -15), (16, 0), (6, 15), (-15, 15), fill=False),
         L((-30, -10), (-15, -10)), L((-30, 10), (-15, 10)), L((16, 0), (30, 0))]
    return g + list(inner)


def wave(fn, x0=-10, x1=10, steps=24):
    return L(*[(x0 + (x1 - x0) * k / steps, fn(k / steps)) for k in range(steps + 1)])


def sys(id, name, graphics, pins, props, desc):
    sym(id, name, "System", "X", graphics, pins, props, None, label_at=(0, 20), desc=desc + SYS_DESC)


sys("sys_iqmod", "IQ modulator", sys_arrow(T(-3, 0, "IQ", 8)),
    [pin(1, "I", -30, -10), pin(2, "Q", -30, 10), pin(3, "out", 30, 0)],
    [prop("I", "I/Q amplitude ratio", "1", numeric=True, required=True, show=True),
     prop("Q", "I/Q phase error", "0", "deg", numeric=True, required=True, show=True)],
    "Combines in-phase and quadrature baseband signals into one complex signal.")

sys("sys_ber", "BER meter", sys_arrow(T(-3, 0, "BER", 7)),
    [pin(1, "ref", -30, -10), pin(2, "rx", -30, 10), pin(3, "ber", 30, 0)],
    [prop("skip", "Bits ignored at start", "0", numeric=True)],
    "Compares received bits (rx) with the reference bits (ref) and outputs the bit error rate.")

_NOISE = [0, -6, 4, -3, 7, -8, 2, 6, -5, 5, -2, 8, -7, 3, 0]
sys("sys_noise", "Noise generator",
    sys_box(L(*[(-10 + 20 * k / (len(_NOISE) - 1), -v) for k, v in enumerate(_NOISE)])),
    [SYS_IN, SYS_OUT],
    [prop("vn", "Noise voltage density", "1e-9", "V/√Hz", numeric=True, required=True, show=True)],
    "Adds white Gaussian noise to the signal.")

sys("sys_pulse_shaper", "Pulse shaper",
    sys_box(L((-12, 8), (12, 8)), wave(lambda t: 8 - 16 * (0.5 - 0.5 * math.cos(2 * math.pi * t)), -7, 7)),
    [SYS_IN, SYS_OUT],
    [prop("shape", "Pulse shape", "cosine", required=True, show=True,
          choices=["cosine", "root_cosine", "gaussian", "rectangular"]),
     prop("rolloff", "Roll-off factor (cosine) or BT (gaussian)", "0.35", numeric=True)],
    "Filters a symbol stream with the chosen pulse shape.")

sys("sys_bitstream", "Bitstream generator",
    sys_box(L((-11, 7), (-6, 7), (-6, -7), (0, -7), (0, 7), (6, 7), (6, -7), (11, -7)), ins=()),
    [pin(1, "out", 30, 0)],
    [prop("type", "Bit pattern", "PRBS_8bit", required=True, show=True,
          choices=["PRBS_7bit", "PRBS_8bit", "PRBS_9bit", "PRBS_15bit", "PRBS_23bit", "PRBS_31bit",
                   "alternating", "ones", "zeros"]),
     prop("rate", "Bit rate", "1Meg", "bit/s", numeric=True, required=True)],
    "Pseudo-random or fixed bit sequence source.")

sys("sys_math", "Math operation",
    sys_arrow(R(-6.5, -1.5, 9, 3, fill=True), R(-3.5, -4.5, 3, 9, fill=True)),
    [pin(1, "a", -30, -10), pin(2, "b", -30, 10), pin(3, "out", 30, 0)],
    [prop("Op", "Operation", "addition", required=True, show=True,
          choices=["addition", "subtraction", "multiplication"])],
    "Adds, subtracts (a - b) or multiplies two signals.")

sys("sys_delay", "Delay", sys_box(T(0, 0, "ΔT", 10)), [SYS_IN, SYS_OUT],
    [prop("delay", "Time delay", "1m", "s", numeric=True, required=True, show=True)],
    "Delays the signal by a fixed time.")

sys("sys_freq_shift", "Frequency shift", sys_box(T(0, 0, "Δf", 10)), [SYS_IN, SYS_OUT],
    [prop("shift", "Frequency shift", "1", "Hz", numeric=True, required=True, show=True)],
    "Shifts the signal spectrum by a fixed frequency.")

sys("sys_attenuator", "Attenuator",
    sys_box(R(-3, -8, 6, 16), L((-15, 0), (-3, 0)), L((3, 0), (15, 0))), [SYS_IN, SYS_OUT],
    [prop("L", "Attenuation", "10", "dB", numeric=True, required=True, show=True)],
    "Scales the signal down by a fixed loss.")

sys("sys_slicer", "Slicer",
    sys_box(*[L((-12 + 3 * k, 0), (-10.5 + 3 * k, 0)) for k in range(8)],
            *[L((0, -12 + 3 * k), (0, -10.5 + 3 * k)) for k in range(8)],
            L((-11, 7), (-3, 7), (-3, 0), (3, 0), (3, -7), (11, -7))),
    [SYS_IN, SYS_OUT],
    [prop("n", "Number of levels", "2", numeric=True, required=True, show=True)],
    "Decides each sample to the nearest of n equally spaced levels.")

sys("sys_function", "Functional block", sys_box(T(0, 0, "ƒ", 12)), [SYS_IN, SYS_OUT],
    [prop("Func", "Function", "magnitude", required=True, show=True,
          choices=["magnitude", "phase", "real", "imaginary", "conjugate", "square", "sqrt", "log10", "exp"])],
    "Applies a function to each sample of the signal.")

sys("sys_dqpsk_enc", "DQPSK encoder",
    [R(-15, -20, 30, 40), T(-5, -8, "1", 7), T(5, -8, "0", 7), T(-5, 8, "0", 7), T(5, 8, "1", 7),
     L((-30, -10), (-15, -10)), L((-30, 10), (-15, 10)), L((15, -10), (30, -10)), L((15, 10), (30, 10))],
    [pin(1, "b1", -30, -10), pin(2, "b2", -30, 10), pin(3, "I", 30, -10), pin(4, "Q", 30, 10)],
    [],
    "Maps bit pairs (b1, b2) to differentially encoded I and Q symbols.")

# -- RF system simulator blocks ------------------------------------------------------
# Blocks for the RF system simulator (no SPICE line). The exported JSON "type"
# is the symbol id unless the symbol sets netlist.type, so the combiner
# variants all export as "combiner". Inputs are "in", outputs "out".
RFSIM_DESC = " For the RF system simulator (no SPICE line)."
IO_PINS = [pin(1, "in", -40, 0), pin(2, "out", 40, 0)]


def combiner(n: int) -> None:
    half = 10 * n
    ys = [-10 * (n - 1) + 20 * k for k in range(n)]
    g = [R(-20, -half, 40, 2 * half), T(0, 0, "Σ", 14), L((20, 0), (40, 0))]
    g += [L((-40, y), (-20, y)) for y in ys]
    pins = [pin(k + 1, f"in{k + 1}", -40, y) for k, y in enumerate(ys)] + [pin(n + 1, "out", 40, 0)]
    sym("combiner" if n == 2 else f"combiner{n}", f"Combiner, {n}-input", "RF", "CB", g, pins,
        [prop("loss", "Loss per input", "0", "dB", numeric=True, show=True)],
        None, label_at=(0, -28), sim_type="combiner",
        desc=f"Sums its {n} inputs, each reduced by the loss. Exports as type \"combiner\"." + RFSIM_DESC)


for _n in (2, 3, 4):
    combiner(_n)

sym("audio_file", "Audio file source", "Sources", "V",
    [*src_body(), R(-9, -4, 5, 8), P((-4, -4), (4, -10), (4, 10), (-4, 4), fill=False), *small_plus()],
    SRC_PINS,
    [prop("file", "WAV file (relative to the schematic)", "message.wav", required=True, show=True),
     prop("amplitude", "Amplitude at full scale (peak)", "1", "V", numeric=True, required=True),
     prop("loop", "Loop playback", "false", choices=["false", "true"]),
     prop("channel", "Channel (0 = first)", "0", numeric=True)],
    None, label_at=(24, -10), desc="Message source that plays a WAV file." + RFSIM_DESC)


def mod_block(id, name, top, bottom, props, desc):
    g = [R(-20, -20, 40, 40), T(0, -6, top, 9), T(0, 8, bottom, 7), L((-40, 0), (-20, 0)), L((20, 0), (40, 0))]
    sym(id, name, "Modulation", "X", g, IO_PINS, props, None, label_at=(0, -28), desc=desc + RFSIM_DESC)


def fc_prop(label="Carrier frequency"):
    return prop("fc", label, "1Meg", "Hz", numeric=True, required=True, show=True)


def power_prop():
    return prop("power", "Carrier power", "0", "dBm", numeric=True, required=True)


def phase_prop(label="Carrier phase"):
    return prop("phase", label, "0", "deg", numeric=True)


def index_prop(default):
    return prop("index", "Modulation index", default, numeric=True, required=True, show=True)


def gain_prop():
    return prop("gain", "Output gain", "1", numeric=True)


mod_block("am_mod", "AM modulator", "AM", "MOD", [fc_prop(), power_prop(), index_prop("0.5"), phase_prop()],
          "Full-carrier AM: A (1 + index · m), m is the message at the input.")
mod_block("dsb_mod", "DSB modulator", "DSB", "MOD", [fc_prop(), power_prop(), index_prop("1")],
          "Double sideband, suppressed carrier: A · index · m.")
mod_block("ssb_mod", "SSB modulator", "SSB", "MOD",
          [fc_prop(), power_prop(), index_prop("1"),
           prop("sideband", "Sideband", "usb", required=True, show=True, choices=["usb", "lsb"]),
           prop("f_low", "Lowest message frequency", "300", "Hz", numeric=True)],
          "Phasing SSB modulator.")
mod_block("fm_mod", "FM modulator", "FM", "MOD",
          [fc_prop(), power_prop(), prop("deviation", "Deviation", "5k", "Hz/V", numeric=True, required=True, show=True)],
          "Frequency modulator; deviation is in Hz per volt of message.")
mod_block("pm_mod", "PM modulator", "PM", "MOD",
          [fc_prop(), power_prop(),
           prop("sensitivity", "Sensitivity", "1", "rad/V", numeric=True, required=True, show=True)],
          "Phase modulator; sensitivity is in radians per volt of message.")
mod_block("envelope_det", "Envelope detector", "ENV", "DET", [fc_prop(), gain_prop()],
          "Output is the magnitude of the envelope about fc; keeps DC.")
mod_block("product_det", "Product detector", "PROD", "DET",
          [fc_prop("BFO frequency"), phase_prop("BFO phase"), gain_prop()],
          "Coherent detector, Re{envelope · e^(−j·phase)}; a BFO offset from the carrier shifts the pitch.")
mod_block("fm_det", "FM detector", "FM", "DET",
          [fc_prop(), prop("deviation", "Deviation", "5k", "Hz/V", numeric=True, required=True, show=True),
           gain_prop()],
          "Frequency discriminator; deviation is in Hz per output volt.")
mod_block("pm_det", "PM detector", "PM", "DET",
          [fc_prop(), prop("sensitivity", "Sensitivity", "1", "rad/V", numeric=True, required=True, show=True),
           gain_prop()],
          "Phase detector; sensitivity is in radians per output volt.")

# Digital modulation. A blank property means "not set": the simulator uses its own
# default, or for dig_demod the value of the dig_mod upstream. SCHEMES and
# DATA_PATTERNS list what the simulator accepts (rfsim/digital.py); pulse and paths
# are free text. The encoder's codes are in rfsim/linecode.py.
SCHEMES = ["bpsk", "qpsk", "8psk", "16qam", "64qam", "ook", "2fsk", "4fsk", "msk", "gmsk", "gfsk"]
DATA_PATTERNS = ["prbs7", "prbs9", "prbs11", "prbs15", "prbs20", "prbs23", "prbs31", "random"]

LINE_CODES = ["nrz-l", "nrz-i", "manchester", "diff-manchester", "bipolar"]


def data_props():
    """Settings of a block whose data are built in or come from its input pin."""
    return [prop("data", "Data pattern (blank = prbs15, external = input pin)", choices=[*DATA_PATTERNS, "external"]),
            prop("data_seed", "Data random seed", numeric=True),
            prop("threshold", "Data threshold (blank = 0.5)", "", "V", numeric=True),
            prop("data_delay", "Data delay (blank = 0)", "", "s", numeric=True)]


def scheme_props(scheme, symbol_rate, show=False):
    given = bool(scheme)
    return [prop("scheme", "Modulation scheme" + ("" if given else " (blank = same as modulator)"), scheme,
                 required=given, show=show, choices=SCHEMES),
            prop("symbol_rate", "Symbol rate", symbol_rate, "sym/s", numeric=True, required=given, show=show),
            prop("pulse", "Pulse shape"),
            prop("alpha", "Roll-off factor", numeric=True),
            prop("span", "Pulse filter span", "", "symbols", numeric=True),
            prop("bt", "Bandwidth-time product BT", numeric=True),
            prop("h", "FSK modulation index h", numeric=True)]


sym("dig_mod", "Digital modulator", "Modulation", "X",
    [R(-20, -20, 40, 40), T(0, -6, "DIG", 9), T(0, 8, "MOD", 7), L((-40, 0), (-20, 0)), L((20, 0), (40, 0))],
    [pin(1, "out", 40, 0), pin(2, "in", -40, 0, needed_when={"data": "external"})],
    [fc_prop(), prop("power", "Average power", "0", "dBm", numeric=True, required=True),
     *scheme_props("qpsk", "100k", show=True),
     *data_props(), phase_prop()],
    None, label_at=(0, -28),
    desc="Digitally modulated carrier. The data are a built-in pattern, or come from the input pin when the "
         "data pattern is external; otherwise the pin can stay open. Blank properties use the simulator's defaults." + RFSIM_DESC)
mod_block("dig_demod", "Digital demodulator", "DIG", "DEMOD",
          [prop("fc", "Carrier frequency (blank = strongest carrier)", "", "Hz", numeric=True), *scheme_props("", ""),
           prop("data", "Data pattern (blank = same as modulator)", choices=DATA_PATTERNS)],
          "Measurement receiver. Blank scheme properties are copied from the digital modulator upstream.")

sym("data_enc", "Data encoder", "Modulation", "X",
    [R(-20, -20, 40, 40), T(0, -6, "DATA", 9), T(0, 8, "ENC", 7), L((-40, 0), (-20, 0)), L((20, 0), (40, 0))],
    [pin(1, "out", 40, 0), pin(2, "in", -40, 0, needed_when={"data": "external"})],
    [prop("code", "Coding", "nrz-l", required=True, show=True, choices=[*LINE_CODES, "4b5b", "8b10b"]),
     prop("bit_rate", "Data bit rate", "100k", "bit/s", numeric=True, required=True, show=True),
     prop("line", "4B/5B, 8B/10B: line code (blank = usual one)", choices=LINE_CODES),
     prop("first_bit", "4B/5B, 8B/10B: first bit of a group (blank = usual)", choices=["msb", "lsb"]),
     prop("high", "High level", "1", "V", numeric=True, required=True),
     prop("low", "Low level (not used by bipolar)", "-1", "V", numeric=True, required=True),
     *data_props()],
    None, label_at=(0, -28),
    desc="Codes data for a line: NRZ-L, NRZ-I, Manchester, differential Manchester, bipolar (AMI), 4B/5B or 8B/10B. "
         "The data are a built-in pattern, or come from the input pin when the data pattern is external; "
         "otherwise the pin can stay open." + RFSIM_DESC)

mod_block("data_dec", "Data decoder", "DATA", "DEC",
          [prop("code", "Coding (blank = same as encoder)", show=True, choices=[*LINE_CODES, "4b5b", "8b10b"]),
           prop("bit_rate", "Data bit rate (blank = same as encoder)", "", "bit/s", numeric=True),
           prop("line", "4B/5B, 8B/10B: line code (blank = same as encoder)", choices=LINE_CODES),
           prop("first_bit", "4B/5B, 8B/10B: first bit of a group (blank = same)", choices=["msb", "lsb"]),
           prop("polarity", "Polarity (blank = same as encoder)", choices=["normal", "inverted"]),
           prop("threshold", "Decision threshold (blank = automatic)", "", "V", numeric=True)],
          "Recovers the data from a data encoder's signal, direct or through a digital modulator and demodulator. "
          "Blank properties are copied from the data encoder upstream.")


def antenna(x):
    return [L((x, 10), (x, -10)), L((x - 5, -10), (x, -3), (x + 5, -10), (x - 5, -10))]


sym("channel", "Propagation channel", "Modulation", "X",
    [R(-20, -20, 40, 40), *antenna(-12), *antenna(12), wave(lambda t: -3 * math.sin(4 * math.pi * t), -5, 5),
     L((-40, 0), (-20, 0), (-20, 10), (-12, 10)), L((12, 10), (20, 10), (20, 0), (40, 0))],
    IO_PINS,
    [prop("loss", "Path loss", "0", "dB", numeric=True, show=True),
     prop("ebn0", "Eb/N0 (needs the bit rate)", "", "dB", numeric=True),
     prop("bit_rate", "Bit rate (for Eb/N0)", "", "bit/s", numeric=True),
     prop("cn0", "C/N0 (instead of Eb/N0)", "", "dB-Hz", numeric=True),
     prop("freq_offset", "Frequency offset", "0", "Hz", numeric=True),
     phase_prop("Phase shift"),
     prop("delay", "Delay", "0", "s", numeric=True),
     prop("paths", "Multipath components"),
     prop("fading", "Fading", "none", required=True, show=True, choices=["none", "rayleigh", "rician"]),
     prop("doppler", "Doppler frequency", "", "Hz", numeric=True),
     prop("k_factor", "Rician K-factor", numeric=True)],
    None, label_at=(0, -28),
    desc="Propagation channel with loss, noise, offsets, multipath and fading. "
         "Set Eb/N0 with the bit rate, or C/N0, to add noise." + RFSIM_DESC)


# Feedback loops: signal in on the left, output on the right, control voltage at the bottom.
def loop_block(id, name, text, props, desc):
    sym(id, name, "Modulation", "X",
        [R(-20, -20, 40, 40), T(0, -6, text, 9), T(0, 13, "ctrl", 7),
         L((-40, 0), (-20, 0)), L((20, 0), (40, 0)), L((0, 20), (0, 40))],
        [*IO_PINS, pin(3, "ctrl", 0, 40)], props, None, label_at=(0, -28), desc=desc + RFSIM_DESC)


loop_block("pll", "Phase-locked loop", "PLL",
           [prop("fc", "Nominal input frequency (blank = strongest carrier)", "", "Hz", numeric=True, show=True),
            prop("bw", "Loop noise bandwidth", "100", "Hz", numeric=True, required=True, show=True),
            prop("damping", "Damping factor", "0.707", numeric=True),
            prop("detector", "Phase detector", "pfd", required=True, show=True,
                 choices=["pfd", "mixer", "bpsk", "qpsk"]),
            prop("n", "Feedback divider N", "1", numeric=True),
            prop("r", "Reference divider R", "1", numeric=True),
            prop("power", "Output power", "7", "dBm", numeric=True, required=True),
            phase_prop("Output phase"),
            prop("kvco", "VCO sensitivity (scales ctrl)", "1k", "Hz/V", numeric=True),
            prop("range", "VCO tuning range, plus or minus (blank = no limit)", "", "Hz", numeric=True),
            prop("pn", "VCO phase noise (blank = none)", "", "dBc/Hz", numeric=True),
            prop("pn_offset", "Phase noise offset", "10k", "Hz", numeric=True)],
           "Phase-locked loop: out is the VCO at fc · N / R, ctrl its tuning voltage. "
           "The bpsk and qpsk detectors recover a suppressed carrier (Costas loop).")
loop_block("agc", "Automatic gain control", "AGC",
           [prop("level", "Output level", "-10", "dBm", numeric=True, required=True, show=True),
            prop("attack", "Attack time constant", "1m", "s", numeric=True, required=True),
            prop("decay", "Decay time constant", "50m", "s", numeric=True, required=True, show=True),
            prop("hang", "Hang time", "0", "s", numeric=True),
            prop("max_gain", "Maximum gain", "60", "dB", numeric=True, required=True),
            prop("min_gain", "Minimum gain", "-20", "dB", numeric=True, required=True),
            prop("nf", "Noise figure", "0", "dB", numeric=True),
            prop("slope", "Control voltage slope", "0.1", "V/dB", numeric=True)],
           "Variable-gain amplifier that holds its output at a level; ctrl is the gain in dB times the slope.")

# -- microstrip (substrate-based, for the custom solver) ----------------------------
# Strips are drawn filled like the microstrip line above. Every part names the
# substrate it sits on through its "subst" property, which defaults to the
# first substrate's reference designator (Subst1).
MS_DESC = " Refers to a substrate block by name. For the custom solver (no SPICE line)."


def subst_prop():
    return prop("subst", "Substrate", "Subst1", required=True, show=True)


def width(key="w", label="Width", default="1m"):
    return prop(key, label, default, "m", numeric=True, required=True, show=True)


def skewed(xl, xr, half_h=5, skew=4, cy=0):
    """Parallelogram strip whose left and right edges cross y=cy at xl and xr."""
    return P((xl - skew, cy + half_h), (xl + skew, cy - half_h), (xr + skew, cy - half_h), (xr - skew, cy + half_h))


def pin_no(x, y, n, anchor="c"):
    return T(x, y, str(n), 7, anchor)


sym("msubstrate", "Microstrip substrate", "Microstrip", "Subst",
    [P((-30, -5), (-20, -15), (40, -15), (30, -5), fill=False), R(-30, -5, 60, 15),
     P((30, -5), (40, -15), (40, 0), (30, 10), fill=False),
     P((-14, -7), (-6, -13), (24, -13), (16, -7))],
    [],
    [prop("er", "Relative permittivity", "9.8", "", numeric=True, required=True, show=True),
     prop("h", "Substrate thickness", "1m", "m", numeric=True, required=True, show=True),
     prop("t", "Metal thickness", "35u", "m", numeric=True, required=True, show=True),
     prop("tand", "Loss tangent", "2e-4", "", numeric=True, required=True, show=True),
     prop("rho", "Metal resistivity", "1.72e-8", "Ω·m", numeric=True, required=True, show=True)],
    None, label_at=(0, 20), pinless=True,
    desc="Substrate definition used by the microstrip parts through their Substrate property; "
         "it has no pins. For the custom solver (no SPICE line).")

sym("mcoupled", "Microstrip coupled lines", "Microstrip", "MS",
    [skewed(-20, 20, 4, 4, -10), skewed(-20, 20, 4, 4, 10),
     L((-40, -20), (-40, -10), (-20, -10)), L((40, -20), (40, -10), (20, -10)),
     L((-40, 20), (-40, 10), (-20, 10)), L((40, 20), (40, 10), (20, 10))],
    [pin(1, "1", -40, -20), pin(2, "2", 40, -20), pin(3, "3", 40, 20), pin(4, "4", -40, 20)],
    [subst_prop(), width(), prop("l", "Length", "10m", "m", numeric=True, required=True, show=True),
     prop("s", "Spacing", "1m", "m", numeric=True, required=True, show=True)],
    None, label_at=(0, 20), desc="Pair of edge-coupled microstrip lines: 1-2 is one line, 4-3 the other." + MS_DESC)

sym("mbend", "Microstrip bend", "Microstrip", "MS",
    [L((-30, 0), (-20, 0)), P((-20, -5), (5, -5), (5, 20), (-5, 20), (-5, 5), (-20, 5)), L((0, 20), (0, 30))],
    [pin(1, "1", -30, 0), pin(2, "2", 0, 30)],
    [subst_prop(), width()],
    None, label_at=(14, -10), desc="Right-angle corner, unmitered." + MS_DESC)

sym("mmbend", "Microstrip mitered bend", "Microstrip", "MS",
    [L((-30, 0), (-20, 0)), P((-20, -5), (-3, -5), (5, 3), (5, 20), (-5, 20), (-5, 5), (-20, 5)), L((0, 20), (0, 30))],
    [pin(1, "1", -30, 0), pin(2, "2", 0, 30)],
    [subst_prop(), width()],
    None, label_at=(14, -10), desc="Right-angle corner with the outside corner cut (mitered)." + MS_DESC)

sym("mstep", "Microstrip step", "Microstrip", "MS",
    [L((-30, 0), (-20, 0)), R(-20, -8, 20, 16, True), R(0, -4, 20, 8, True), L((20, 0), (30, 0)),
     pin_no(-26, 6, 1), pin_no(26, 6, 2)],
    [pin(1, "1", -30, 0), pin(2, "2", 30, 0)],
    [subst_prop(), width("w1", "Width at pin 1", "2m"), width("w2", "Width at pin 2", "1m")],
    None, label_at=(0, -22), desc="Step in width between two lines." + MS_DESC)

sym("mtee", "Microstrip T-junction", "Microstrip", "MS",
    [L((-30, 0), (-20, 0)), P((-20, -5), (20, -5), (20, 5), (5, 5), (5, 20), (-5, 20), (-5, 5), (-20, 5)),
     L((20, 0), (30, 0)), L((0, 20), (0, 30)),
     pin_no(-26, 6, 1), pin_no(26, 6, 2), pin_no(5, 26, 3, "l")],
    [pin(1, "1", -30, 0), pin(2, "2", 30, 0), pin(3, "3", 0, 30)],
    [subst_prop(), width("w1", "Width at pin 1"), width("w2", "Width at pin 2"), width("w3", "Width at pin 3", "2m")],
    None, label_at=(0, -22), desc="T-junction: through line 1-2 with a branch at pin 3." + MS_DESC)

sym("mcross", "Microstrip cross", "Microstrip", "MS",
    [P((-20, -5), (-5, -5), (-5, -20), (5, -20), (5, -5), (20, -5), (20, 5), (5, 5), (5, 20),
       (-5, 20), (-5, 5), (-20, 5)),
     L((-30, 0), (-20, 0)), L((0, -30), (0, -20)), L((20, 0), (30, 0)), L((0, 20), (0, 30)),
     pin_no(-26, 6, 1), pin_no(-5, -26, 2, "r"), pin_no(26, -6, 3), pin_no(5, 26, 4, "l")],
    [pin(1, "1", -30, 0), pin(2, "2", 0, -30), pin(3, "3", 30, 0), pin(4, "4", 0, 30)],
    [subst_prop(), width("w1", "Width at pin 1"), width("w2", "Width at pin 2", "2m"),
     width("w3", "Width at pin 3"), width("w4", "Width at pin 4", "2m")],
    None, label_at=(14, -10), desc="Four-way crossing; pins go left, top, right, bottom." + MS_DESC)

sym("mopen", "Microstrip open end", "Microstrip", "MS",
    [L((-30, 0), (-10, 0)), skewed(-10, 10)],
    [pin(1, "1", -30, 0)],
    [subst_prop(), width()],
    None, label_at=(0, -22), desc="End effect of an open-circuited line." + MS_DESC)


def _fan(apex_y, rad, half_angle, steps=12):
    pts = [(0, apex_y)]
    for i in range(steps + 1):
        a = math.radians(90 - half_angle + 2 * half_angle * i / steps)
        pts.append((rad * math.cos(a), apex_y - rad * math.sin(a)))
    return P(*pts)


sym("mrstub", "Microstrip radial stub", "Microstrip", "MS",
    [_fan(0, 22, 35), L((0, 0), (0, 20))],
    [pin(1, "1", 0, 20)],
    [subst_prop(), width("ri", "Inner radius (width at pin)", "1m"),
     prop("ro", "Outer radius", "10m", "m", numeric=True, required=True, show=True),
     prop("alpha", "Angle", "60", "deg", numeric=True, required=True, show=True)],
    None, label_at=(14, -10), desc="Radial (fan) stub fed at its point." + MS_DESC)

sym("mgap", "Microstrip gap", "Microstrip", "MS",
    [L((-30, 0), (-20, 0)), skewed(-20, -6), skewed(6, 20), L((20, 0), (30, 0)),
     pin_no(-26, -6, 1), pin_no(26, 6, 2)],
    [pin(1, "1", -30, 0), pin(2, "2", 30, 0)],
    [subst_prop(), width("w1", "Width at pin 1"), width("w2", "Width at pin 2"),
     prop("s", "Gap", "1m", "m", numeric=True, required=True, show=True)],
    None, label_at=(0, -22), desc="Series gap between two line ends." + MS_DESC)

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
         prop("z0", "Reference impedance", "50", "Ω", numeric=True, required=True),
         *([prop("nf", "Noise figure (blank = from the file)", "", "dB", numeric=True)] if n > 1 else [])],
        None, label_at=(0, -22),
        desc=f"Data-defined {n}-port from a Touchstone .s{n}p file; pin {n + 1} is the common "
             "reference. For the custom solver (no SPICE line).")


for _n in range(1, 9):
    sparam_block(_n)

# -- subsystems (hierarchical diagrams for the RF simulator) --------------------------
def subsystem(sid, name, pins, desc):
    """A double-outlined box that stands for another schematic. ``pins``: (name, side, y)."""
    g = [R(-30, -20, 60, 40), R(-27, -17, 54, 34)]
    out = []
    for k, (label, side, y) in enumerate(pins, start=1):
        if side == "b":
            g += [L((0, 20), (0, 40)), T(0, 11, label, 7)]
            out.append(pin(k, label, 0, 40))
            continue
        sgn = -1 if side == "l" else 1
        g += [L((sgn * 50, y), (sgn * 30, y)), T(sgn * 24, y, label, 7, side)]
        out.append(pin(k, label, sgn * 50, y))
    sym(sid, name, "Subsystems", "U", g, out,
        [prop("file", "Schematic (.schx)", "", required=True, show=True),
         prop("params", "Parameter changes, e.g. A1.gain=20")],
        None, label_at=(0, -28),
        desc=desc + " Stands for another schematic: each pin joins the net with the same label inside it. "
             "Used by the RF simulator (no SPICE line).")


subsystem("subsys", "Subsystem", [("in", "l", 0), ("out", "r", 0)], "One input, one output.")
subsystem("subsys_lo", "Subsystem with LO", [("in", "l", 0), ("lo", "b", 0), ("out", "r", 0)],
          "Input, local oscillator and output, for a converter or front end.")
subsystem("subsys_out2", "Subsystem, two outputs", [("in", "l", 0), ("out1", "r", -10), ("out2", "r", 10)],
          "One input, two outputs.")
subsystem("subsys_src", "Subsystem, source", [("out", "r", 0)], "One output, for a transmitter or oscillator.")

# -- logic (ngspice XSPICE digital models) --------------------------------------
# Each part converts its analog inputs to digital with an adc_bridge, runs an
# XSPICE gate or flip-flop, and drives its outputs back through a dac_bridge.
# "[[" and "]]" are literal brackets in templates (XSPICE vector ports).
def logic_props(delay_label="Propagation delay"):
    return [prop("vth", "Input threshold", "2.5", "V", numeric=True, required=True),
            prop("vdd", "Output high level", "5", "V", numeric=True, required=True),
            prop("tpd", delay_label, "10n", "s", numeric=True, required=True)]


def bridges(ins, outs, core):
    """SPICE lines around an XSPICE core. ``ins``/``outs`` are (net, digital node) pairs."""
    a_in = " ".join(n for n, _ in ins)
    d_in = " ".join(d for _, d in ins)
    d_out = " ".join(d for _, d in outs)
    a_out = " ".join(n for n, _ in outs)
    return "\n".join([
        f"A{{refdes}}_in [[{a_in}]] [[{d_in}]] {{refdes}}_adc",
        ".model {refdes}_adc adc_bridge(in_low={vth} in_high={vth})",
        *core,
        f"A{{refdes}}_out [[{d_out}]] [[{a_out}]] {{refdes}}_dac",
        ".model {refdes}_dac dac_bridge(out_low=0 out_high={vdd})",
    ])


def bezier(p0, p1, p2, steps=10):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1])
            for t in (i / steps for i in range(steps + 1))]


GATES = {  # id: (name, shape, inverted output, XSPICE model)
    "and": ("AND", "and", False, "d_and"),
    "nand": ("NAND", "and", True, "d_nand"),
    "or": ("OR", "or", False, "d_or"),
    "nor": ("NOR", "or", True, "d_nor"),
    "xor": ("XOR", "xor", False, "d_xor"),
    "xnor": ("XNOR", "xor", True, "d_xnor"),
}


def gate(gid: str, n: int) -> None:
    """US distinctive-shape gate with ``n`` inputs on a 20-unit pitch.
    Pins 1..n are the inputs (top to bottom), pin n+1 is the output."""
    name, shape, bubble, model = GATES[gid]
    H = max(40, 20 * n)
    h = H / 2
    wb = 40 + (H - 40) / 4          # body length grows a little with height
    x0, x1 = -20, -20 + wb          # back and tip of the body
    out_x = -(-(x1 + 14) // 10) * 10
    ys = [int((k - (n - 1) / 2) * 20) for k in range(n)]
    g = []
    if shape == "and":
        rx = wb / 2
        xf = x1 - rx
        arc = [(xf + rx * math.cos(a), h * math.sin(a))
               for a in (math.radians(-90 + 180 * i / 16) for i in range(17))]
        g.append(P((x0, h), (x0, -h), *arc, fill=False))
        back = {y: x0 for y in ys}
    else:
        b = 0.2 * wb

        def back_x(y):
            return x0 + b * (1 - (y / h) ** 2)

        top = bezier((x0, -h), (x0 + 0.55 * wb, -h), (x1, 0))
        bot = bezier((x1, 0), (x0 + 0.55 * wb, h), (x0, h))
        rear = [(back_x(h - H * i / 10), h - H * i / 10) for i in range(1, 10)]
        g.append(P(*top, *bot[1:], *rear, fill=False))
        back = {y: back_x(y) for y in ys}
        if shape == "xor":
            g.append(L(*[(back_x(h - H * i / 10) - 6, h - H * i / 10) for i in range(11)]))
            back = {y: back_x(y) - 6 for y in ys}
    for y in ys:
        g.append(L((-40, y), (back[y], y)))
    end = x1
    if bubble:
        g.append(C(r(x1 + 3), 0, 3))
        end = x1 + 6
    g.append(L((end, 0), (out_x, 0)))
    pins = [pin(k + 1, f"in{k + 1}", -40, y) for k, y in enumerate(ys)]
    pins.append(pin(n + 1, "out", out_x, 0))
    ins = [(f"{{n{k + 1}}}", f"{{refdes}}_i{k + 1}") for k in range(n)]
    core = [f"A{{refdes}} [[{' '.join(d for _, d in ins)}]] {{refdes}}_o {{refdes}}_g",
            f".model {{refdes}}_g {model}(rise_delay={{tpd}} fall_delay={{tpd}})"]
    sym(f"{gid}{n}", f"{name} gate, {n}-input", "Logic", "U", g, pins, logic_props(),
        bridges(ins, [(f"{{n{n + 1}}}", "{refdes}_o")], core), label_at=(0, -20),
        desc=f"{n}-input {name}. Simulates in ngspice (XSPICE {model}); "
             "inputs switch at the threshold, the output swings 0 to the high level.")


for _gid in GATES:
    for _n in (2, 3, 4):
        gate(_gid, _n)


def triangle(bubble: bool, schmitt: bool):
    g = [L((-40, 0), (-20, 0)), P((-20, -15), (-20, 15), (16, 0), fill=False)]
    if schmitt:  # hysteresis loop glyph
        g += [L((-17, 4), (-9, 4), (-9, -4)), L((-13, 4), (-13, -4), (-5, -4))]
    if bubble:
        g += [C(19, 0, 3), L((22, 0), (40, 0))]
    else:
        g.append(L((16, 0), (40, 0)))
    return g


BUF_PINS = [pin(1, "in", -40, 0), pin(2, "out", 40, 0)]

sym("inverter", "Inverter", "Logic", "U", triangle(True, False), BUF_PINS, logic_props(),
    bridges([("{n1}", "{refdes}_i")], [("{n2}", "{refdes}_o")],
            ["A{refdes} {refdes}_i {refdes}_o {refdes}_g",
             ".model {refdes}_g d_inverter(rise_delay={tpd} fall_delay={tpd})"]),
    label_at=(0, -20), desc="NOT gate. Simulates in ngspice (XSPICE d_inverter).")
sym("buffer", "Buffer", "Logic", "U", triangle(False, False), BUF_PINS, logic_props(),
    bridges([("{n1}", "{refdes}_i")], [("{n2}", "{refdes}_o")],
            ["A{refdes} {refdes}_i {refdes}_o {refdes}_g",
             ".model {refdes}_g d_buffer(rise_delay={tpd} fall_delay={tpd})"]),
    label_at=(0, -20), desc="Non-inverting buffer. Simulates in ngspice (XSPICE d_buffer).")

# Differential-output inverter: one input, complementary outputs. "out" (top,
# with the bubble) is NOT in; "~out" (bottom) is its complement, equal to in.
sym("inverter_diff", "Inverter, differential output", "Logic", "U",
    [L((-40, 0), (-20, 0)), P((-20, -20), (-20, 20), (20, 0), fill=False),
     C(6.7, -10, 3), L((9.7, -10), (40, -10)), L((0, 10), (40, 10))],  # bubble touches the sloped edge
    [pin(1, "in", -40, 0), pin(2, "out", 40, -10), pin(3, "~out", 40, 10)], logic_props(),
    bridges([("{n1}", "{refdes}_i")], [("{n2}", "{refdes}_o"), ("{n3}", "{refdes}_ob")],
            ["A{refdes} {refdes}_i {refdes}_o {refdes}_g",
             ".model {refdes}_g d_inverter(rise_delay={tpd} fall_delay={tpd})",
             "A{refdes}_b {refdes}_i {refdes}_ob {refdes}_gb",
             ".model {refdes}_gb d_buffer(rise_delay={tpd} fall_delay={tpd})"]),
    label_at=(0, -30), desc="Inverter with complementary outputs from a single-ended input: "
                           "out (bubble) is NOT in, ~out is its complement. "
                           "Simulates in ngspice (XSPICE d_inverter and d_buffer).")


def schmitt_props():
    return [prop("vlo", "Input low (hyst in_low)", "2.2", "V", numeric=True, required=True),
            prop("vhi", "Input high (hyst in_high)", "2.6", "V", numeric=True, required=True),
            prop("hyst", "Hysteresis", "0.5", "V", numeric=True, required=True),
            prop("vdd", "Output high level", "5", "V", numeric=True, required=True)]


def schmitt_spice(lo, hi, out="{n2}", tag=""):
    return (f"A{{refdes}}{tag} {{n1}} {out} {{refdes}}_h{tag}\n"
            f".model {{refdes}}_h{tag} hyst(in_low={{vlo}} in_high={{vhi}} hyst={{hyst}} "
            f"out_lower_limit={lo} out_upper_limit={hi} input_domain=0.01 fraction=TRUE)")


SCHMITT_DESC = ("Simulates in ngspice (XSPICE hyst): the output switches as the input rises past about "
                "in_high + hysteresis and falls back below about in_low - hysteresis.")
sym("schmitt_buffer", "Schmitt buffer", "Logic", "U", triangle(False, True), BUF_PINS, schmitt_props(),
    schmitt_spice("0", "{vdd}"), label_at=(0, -20), desc="Non-inverting Schmitt trigger. " + SCHMITT_DESC)
sym("schmitt_inverter", "Schmitt inverter", "Logic", "U", triangle(True, True), BUF_PINS, schmitt_props(),
    schmitt_spice("{vdd}", "0"), label_at=(0, -20), desc="Inverting Schmitt trigger. " + SCHMITT_DESC)

# Schmitt buffer with complementary outputs: "out" (top) follows in, "~out"
# (bottom, with the bubble) is its inverse. Same triangle as inverter_diff.
sym("schmitt_buffer_diff", "Schmitt buffer, differential output", "Logic", "U",
    [L((-40, 0), (-20, 0)), P((-20, -20), (-20, 20), (20, 0), fill=False),
     L((-17, 4), (-9, 4), (-9, -4)), L((-13, 4), (-13, -4), (-5, -4)),  # hysteresis loop glyph
     L((0, -10), (40, -10)), C(6.7, 10, 3), L((9.7, 10), (40, 10))],  # bubble touches the sloped edge
    [pin(1, "in", -40, 0), pin(2, "out", 40, -10), pin(3, "~out", 40, 10)], schmitt_props(),
    schmitt_spice("0", "{vdd}") + "\n" + schmitt_spice("{vdd}", "0", "{n3}", "b"),
    label_at=(0, -30), desc="Schmitt trigger with complementary outputs from a single-ended input: "
                           "out follows in, ~out (bubble) is its inverse. " + SCHMITT_DESC)


def flipflop(fid, name, model, inputs, desc):
    """Rising-edge flip-flop in a 60x60 box. ``inputs`` maps pin name to y on
    the left edge; "CLK" gets the clock triangle. Q and Q-bar are on the right."""
    g = [R(-30, -30, 60, 60)]
    pins = []
    for k, (label, y) in enumerate(inputs, start=1):
        g.append(L((-50, y), (-30, y)))
        if label == "CLK":
            g.append(L((-30, y - 6), (-22, y), (-30, y + 6)))
        else:
            g.append(T(-26, y, label, 9, "l"))
        pins.append(pin(k, label, -50, y))
    nq = len(inputs) + 1
    g += [L((30, -20), (50, -20)), T(26, -20, "Q", 9, "r"),
          L((30, 20), (50, 20)), T(26, 20, "Q", 9, "r"), L((19, 13), (26, 13))]
    pins += [pin(nq, "Q", 50, -20), pin(nq + 1, "~Q", 50, 20)]
    ins = [(f"{{n{k}}}", f"{{refdes}}_{label.lower()}") for k, (label, _y) in enumerate(inputs, start=1)]
    core = [f"A{{refdes}} {' '.join(d for _, d in ins)} NULL NULL {{refdes}}_q {{refdes}}_qb {{refdes}}_g",
            f".model {{refdes}}_g {model}(clk_delay={{tpd}})"]
    sym(fid, name, "Logic", "U", g, pins, logic_props("Clock-to-output delay"),
        bridges(ins, [(f"{{n{nq}}}", "{refdes}_q"), (f"{{n{nq + 1}}}", "{refdes}_qb")], core),
        label_at=(0, -20), desc=f"{desc} Rising-edge clocked. Simulates in ngspice (XSPICE {model}).")


flipflop("dff", "D flip-flop", "d_dff", [("D", -20), ("CLK", 20)], "Q takes D on each clock edge.")
flipflop("srff", "SR flip-flop", "d_srff", [("S", -20), ("CLK", 0), ("R", 20)],
         "Clocked set/reset; S and R both high is not allowed.")
flipflop("jkff", "JK flip-flop", "d_jkff", [("J", -20), ("CLK", 0), ("K", 20)],
         "Clocked JK; J and K both high toggles Q.")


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
