"""Editing helpers for symbol definitions (plain dicts in the symbol file format).

Used by the graphical symbol editor; kept free of Qt so it can be tested and
reused by other tools.
"""

from __future__ import annotations

import copy
import math
import re
from typing import Any

from .geometry import GRID
from .symbols import SymbolDef, SymbolError
from .writers import _PLACEHOLDER, TemplateError, render_template

Graphic = dict[str, Any]
SymbolData = dict[str, Any]

LABEL_SIDES = {"right": [14, -10], "left": [-14, -10], "above": [0, -20], "below": [0, 20]}


def blank_symbol(sid: str = "new_symbol") -> SymbolData:
    return {
        "id": sid,
        "name": "New symbol",
        "category": "Custom",
        "refPrefix": "X",
        "labelAt": list(LABEL_SIDES["right"]),
        "graphics": [],
        "pins": [],
        "props": [],
        "netlist": {"spice": ""},
    }


def label_side(data: SymbolData) -> str:
    x, y = data.get("labelAt", LABEL_SIDES["right"])
    if abs(x) >= abs(y):
        return "right" if x >= 0 else "left"
    return "above" if y < 0 else "below"


def round_coord(v: float) -> float | int:
    v = round(float(v), 2)
    return int(v) if v == int(v) else v


# -- geometry of one graphic -----------------------------------------------------------
def translate(g: Graphic, dx: float, dy: float) -> None:
    if "points" in g:
        g["points"] = [[round_coord(x + dx), round_coord(y + dy)] for x, y in g["points"]]
    for key in ("at", "center"):
        if key in g:
            g[key] = [round_coord(g[key][0] + dx), round_coord(g[key][1] + dy)]


def arc_endpoints(g: Graphic) -> tuple[tuple[float, float], tuple[float, float]]:
    cx, cy = g["center"]
    r = g["r"]

    def at(deg: float) -> tuple[float, float]:
        return cx + r * math.cos(math.radians(deg)), cy - r * math.sin(math.radians(deg))

    return at(g["start"]), at(g["start"] + g["span"])


def screen_angle(cx: float, cy: float, x: float, y: float) -> float:
    """Angle of (x, y) about (cx, cy), counter-clockwise from 3 o'clock as seen on screen."""
    return math.degrees(math.atan2(-(y - cy), x - cx)) % 360


def handles(g: Graphic) -> list[tuple[float, float]]:
    """Points the user can drag to reshape a graphic."""
    t = g["type"]
    if t in ("line", "poly"):
        return [(x, y) for x, y in g["points"]]
    if t == "rect":
        x, y = g["at"]
        w, h = g["size"]
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    if t == "circle":
        return [(g["center"][0] + g["r"], g["center"][1])]
    if t == "arc":
        return list(arc_endpoints(g))
    return []


def move_handle(g: Graphic, index: int, x: float, y: float) -> None:
    """Move handle ``index`` (from :func:`handles`) to (x, y)."""
    t = g["type"]
    if t in ("line", "poly"):
        g["points"][index] = [round_coord(x), round_coord(y)]
    elif t == "rect":
        corners = handles(g)
        ox, oy = corners[(index + 2) % 4]  # the opposite corner stays put
        g["at"] = [round_coord(min(x, ox)), round_coord(min(y, oy))]
        g["size"] = [round_coord(abs(x - ox)), round_coord(abs(y - oy))]
    elif t == "circle":
        g["r"] = round_coord(max(0.5, math.hypot(x - g["center"][0], y - g["center"][1])))
    elif t == "arc":
        cx, cy = g["center"]
        ang = screen_angle(cx, cy, x, y)
        end = (g["start"] + g["span"]) % 360
        if index == 0:
            g["start"] = round_coord(ang)
            g["span"] = round_coord((end - ang) % 360 or 360)
        else:
            g["span"] = round_coord((ang - g["start"]) % 360 or 360)
        g["r"] = round_coord(max(0.5, math.hypot(x - cx, y - cy)))


def bounds(g: Graphic) -> tuple[float, float, float, float]:
    """Rough bounding box (x0, y0, x1, y1); text uses a size estimate."""
    t = g["type"]
    if t in ("line", "poly"):
        xs = [p[0] for p in g["points"]]
        ys = [p[1] for p in g["points"]]
        return min(xs), min(ys), max(xs), max(ys)
    if t == "rect":
        x, y = g["at"]
        w, h = g["size"]
        return x, y, x + w, y + h
    if t == "arc":
        # The ends, and each of 3, 12, 9 and 6 o'clock that the arc passes through.
        (cx, cy), r = g["center"], g["r"]
        first, span = (g["start"], g["span"]) if g["span"] >= 0 else (g["start"] + g["span"], -g["span"])
        pts = [*arc_endpoints(g)]
        for deg, dx, dy in ((0, r, 0), (90, 0, -r), (180, -r, 0), (270, 0, r)):
            if (deg - first) % 360 <= span:
                pts.append((cx + dx, cy + dy))
        return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)
    if t == "circle":
        cx, cy = g["center"]
        r = g["r"]
        return cx - r, cy - r, cx + r, cy + r
    x, y = g["at"]
    size = g.get("size", 9)
    w = 0.6 * size * len(g.get("text", ""))
    left = {"l": x, "r": x - w}.get(g.get("anchor", "c"), x - w / 2)
    return left, y - size / 2, left + w, y + size / 2


# -- pins -------------------------------------------------------------------------------
def snap(v: float, step: float) -> float:
    return round_coord(round(v / step) * step)


def next_pin_number(data: SymbolData) -> int:
    return max((int(p["number"]) for p in data.get("pins", [])), default=0) + 1


def pin_at(data: SymbolData, x: float, y: float) -> int | None:
    for i, p in enumerate(data.get("pins", [])):
        if p["at"][0] == x and p["at"][1] == y:
            return i
    return None


def add_pin(data: SymbolData, x: float, y: float) -> int | None:
    """Add a pin at the nearest grid point; returns its index, or None if one is already there."""
    x, y = int(snap(x, GRID)), int(snap(y, GRID))
    if pin_at(data, x, y) is not None:
        return None
    n = next_pin_number(data)
    data.setdefault("pins", []).append({"number": n, "name": str(n), "at": [x, y]})
    return len(data["pins"]) - 1


def renumber_pins(data: SymbolData) -> None:
    """Number pins 1..n in their current order, updating {nN} placeholders to match."""
    pins = data.get("pins", [])
    mapping = {int(p["number"]): i + 1 for i, p in enumerate(pins)}
    for i, p in enumerate(pins):
        p["number"] = i + 1

    def fix(text: str) -> str:
        return re.sub(r"\{n(\d+)\}", lambda m: f"{{n{mapping.get(int(m.group(1)), int(m.group(1)))}}}", text)

    tpl = data.get("netlist", {}).get("spice")
    if isinstance(tpl, str):
        data["netlist"]["spice"] = fix(tpl)
    elif isinstance(tpl, dict):
        data["netlist"]["spice"] = {k: fix(v) if k != "by" else v for k, v in tpl.items()}


# -- checking ---------------------------------------------------------------------------
def _templates(data: SymbolData) -> list[str]:
    tpl = data.get("netlist", {}).get("spice")
    if isinstance(tpl, str):
        return [tpl] if tpl.strip() else []
    if isinstance(tpl, dict):
        return [v for k, v in tpl.items() if k != "by" and isinstance(v, str)]
    return []


def check_symbol(data: SymbolData) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). Errors stop a save; warnings are advice."""
    errors: list[str] = []
    warnings: list[str] = []
    sid = str(data.get("id", ""))
    if not re.match(r"^[A-Za-z0-9_\-]+$", sid):
        errors.append("The id must be letters, digits, _ or - (no spaces).")
    try:
        SymbolDef.from_dict(data, source=sid or "symbol")
    except SymbolError as exc:
        errors.append(str(exc))
    for g in data.get("graphics", []):
        if g.get("type") in ("line",) and len(g.get("points", [])) < 2:
            errors.append("A line needs at least two points.")
        if g.get("type") == "poly" and len(g.get("points", [])) < 3:
            errors.append("A polygon needs at least three points.")
    keys = [p.get("key", "") for p in data.get("props", [])]
    for k in keys:
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k or ""):
            errors.append(f"Property key '{k}' must start with a letter and use letters, digits and _.")
    if len(set(keys)) != len(keys):
        errors.append("Two properties have the same key.")
    pin_numbers = {int(p["number"]) for p in data.get("pins", []) if str(p.get("number", "")).isdigit()}
    used: set[int] = set()
    kind = data.get("kind", "element")
    for tpl in _templates(data):
        for name in _PLACEHOLDER.findall(tpl):
            if name == "refdes":
                continue
            m = re.fullmatch(r"n(\d+)", name)
            if m:
                used.add(int(m.group(1)))
                if int(m.group(1)) not in pin_numbers:
                    errors.append(f"The SPICE template uses {{{name}}} but there is no pin {m.group(1)}.")
            elif name not in keys:
                errors.append(f"The SPICE template uses {{{name}}} but there is no property '{name}'.")
    if kind == "element" and _templates(data):
        unused = sorted(pin_numbers - used)
        if unused:
            warnings.append("Pins not used in the SPICE template: " + ", ".join(map(str, unused)) + ".")
    if kind == "element" and not _templates(data):
        warnings.append("No SPICE template: the part is exported to the JSON circuit only.")
    if not data.get("graphics"):
        warnings.append("The symbol has no drawing.")
    return errors, warnings


def preview_spice(data: SymbolData) -> str:
    """The SPICE line(s) for one placed copy, with pin N on net N<N>."""
    tpl = data.get("netlist", {}).get("spice")
    if isinstance(tpl, dict):
        key = tpl.get("by", "")
        default = next((p.get("default", "") for p in data.get("props", []) if p.get("key") == key), "")
        tpl = tpl.get(default, "")
    if not tpl:
        return ""
    values = {p["key"]: str(p.get("default", "")) for p in data.get("props", []) if "key" in p}
    values["refdes"] = f"{data.get('refPrefix', 'X')}1"
    for p in data.get("pins", []):
        values[f"n{p['number']}"] = f"N{p['number']}"
    try:
        return render_template(tpl, values)
    except TemplateError as exc:
        return f"(template error: {exc})"


def clean_copy(data: SymbolData) -> SymbolData:
    """A deep copy ready to save as a library file (no kept-copy marker)."""
    out = copy.deepcopy(data)
    out.pop("baseId", None)
    return out
