"""Read symbol artwork from an ASCII DXF file and turn it into symbol graphics.

Two steps, both free of Qt:

    drawing = read_dxf(path.read_bytes())       # shapes in the file's own units
    art = to_symbol(drawing, scale=100)         # graphics and pins in symbol units

A drawing's shapes use the symbol file's primitives (docs/symbol-format.md) but
with y growing upwards and unrounded coordinates. Entities with no equivalent
primitive (ellipses, splines, bulged polylines, stretched arcs) become polylines.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from .geometry import GRID
from .symbol_edit import bounds, round_coord

Point = tuple[float, float]
Shape = dict[str, Any]
Matrix = tuple[float, float, float, float, float, float]  # x' = ax + cy + e, y' = bx + dy + f
Pairs = list[tuple[int, str]]

IDENTITY: Matrix = (1, 0, 0, 1, 0, 0)
MIRROR_X: Matrix = (-1, 0, 0, 1, 0, 0)
MAX_SHAPES = 2000
MAX_BLOCK_DEPTH = 16
FLATTEN_STEP = 7.5       # degrees per segment when a curve becomes a polyline

# $INSUNITS code -> symbol units per drawing unit, taking a 0.1 inch pin grid as one grid step
UNIT_SCALES = {1: 100.0, 4: 10 / 2.54, 5: 100 / 2.54, 8: 1e-4, 9: 0.1, 13: 0.01 / 2.54}
UNIT_NAMES = {1: "inches", 4: "mm", 5: "cm", 8: "microinches", 9: "mils", 13: "microns"}
# Tried when the declared unit gives an unlikely size (many tools leave it wrong or unset).
COMMON_SCALES = (100.0, 10 / 2.54, 4.0, 10.0, 2.0, 1.0, 0.1)
LIKELY_SIZE = (15.0, 400.0)   # longest side of a plausible symbol, symbol units
FALLBACK_SIZE = 60.0
PIN_TOLERANCE = 0.5           # how far a lead's end may be from a grid point, symbol units


class DxfError(ValueError):
    pass


@dataclass
class Drawing:
    shapes: list[Shape] = field(default_factory=list)
    skipped: Counter[str] = field(default_factory=Counter)   # entity type -> how many were left out
    units: int = 0                                           # $INSUNITS

    def size(self) -> tuple[float, float]:
        x0, y0, x1, y1 = extent(self.shapes)
        return x1 - x0, y1 - y0


@dataclass
class Artwork:
    graphics: list[Shape]
    pins: list[tuple[int, int]]   # suggested pins, in reading order down each column
    off_grid: int                 # lead ends too far from a grid point for a pin
    scale: float


# -- 2-D transforms --------------------------------------------------------------------
def compose(outer: Matrix, inner: Matrix) -> Matrix:
    a, b, c, d, e, f = outer
    p, q, r, s, t, u = inner
    return (a * p + c * q, b * p + d * q, a * r + c * s, b * r + d * s, a * t + c * u + e, b * t + d * u + f)


def apply(m: Matrix, p: Point) -> Point:
    return m[0] * p[0] + m[2] * p[1] + m[4], m[1] * p[0] + m[3] * p[1] + m[5]


def _rotation(degrees: float) -> Matrix:
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return (c, s, -s, c, 0, 0)


def _keeps_circles(m: Matrix) -> bool:
    a, b, c, d = m[:4]
    size = max(math.hypot(a, b), math.hypot(c, d))
    return abs(math.hypot(a, b) - math.hypot(c, d)) <= 1e-6 * size and abs(a * c + b * d) <= 1e-6 * size * size


def _arc_points(center: Point, r: float, start: float, span: float) -> list[Point]:
    n = max(2, math.ceil(abs(span) / FLATTEN_STEP))
    angles = (math.radians(start + span * i / n) for i in range(n + 1))
    return [(center[0] + r * math.cos(t), center[1] + r * math.sin(t)) for t in angles]


def transform(shape: Shape, m: Matrix) -> Shape:
    g = dict(shape)
    t = g["type"]
    if t in ("line", "poly"):
        g["points"] = [apply(m, p) for p in g["points"]]
    elif t == "text":
        dx, dy = g["dir"]
        vx, vy = m[0] * dx + m[2] * dy, m[1] * dx + m[3] * dy
        length = math.hypot(vx, vy) or 1.0
        g.update(at=apply(m, g["at"]), dir=(vx / length, vy / length),
                 size=g["size"] * math.sqrt(abs(m[0] * m[3] - m[1] * m[2])))
    elif not _keeps_circles(m):
        if t == "circle":
            g = {"type": "poly", "points": _arc_points(g["center"], g["r"], 0, 360)[:-1], "fill": g.get("fill", False)}
        else:
            g = {"type": "line", "points": _arc_points(g["center"], g["r"], g["start"], g["span"])}
        return transform(g, m)
    else:
        g["center"] = apply(m, g["center"])
        g["r"] = g["r"] * math.hypot(m[0], m[1])
        if t == "arc":
            mirrored = m[0] * m[3] - m[1] * m[2] < 0
            begin = g["start"] + g["span"] if mirrored else g["start"]   # stays counter-clockwise
            rad = math.radians(begin)
            vx, vy = math.cos(rad), math.sin(rad)
            g["start"] = math.degrees(math.atan2(m[1] * vx + m[3] * vy, m[0] * vx + m[2] * vy)) % 360
    return g


def extent(shapes: list[Shape]) -> tuple[float, float, float, float]:
    """Bounding box of the shapes, ignoring text unless there is nothing else."""
    boxes = [_box(g) for g in shapes if g["type"] != "text"] or [(*g["at"], *g["at"]) for g in shapes]
    if not boxes:
        return 0, 0, 0, 0
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def _box(g: Shape) -> tuple[float, float, float, float]:
    if g["type"] == "arc":
        # bounds() has y growing downwards, so its box is flipped about the centre.
        x0, y0, x1, y1 = bounds(g)
        cy = g["center"][1]
        return x0, 2 * cy - y1, x1, 2 * cy - y0
    return bounds(g)


# -- reading the file ------------------------------------------------------------------
def _decode(data: bytes) -> str:
    if data.startswith(b"AutoCAD Binary DXF"):
        raise DxfError("This is a binary DXF file. Save it again as an ASCII (text) DXF.")
    if re.match(rb"AC10\d\d", data):
        raise DxfError("This is a DWG file, not a DXF file. Export it as DXF.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        page = re.search(rb"\$DWGCODEPAGE\s+3\s+ansi_(\d+)", data, re.IGNORECASE)
        try:
            return data.decode(f"cp{page.group(1).decode()}" if page else "cp1252", errors="replace")
        except LookupError:
            return data.decode("cp1252", errors="replace")


def _tags(text: str) -> Pairs:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: Pairs = []
    for i in range(0, len(lines) - 1, 2):
        try:
            code = int(lines[i])
        except ValueError:
            if not lines[i].strip() and not any(s.strip() for s in lines[i:]):
                break
            raise DxfError(f"This is not a valid DXF file (line {i + 1} should be a group code).") from None
        if code != 999:   # comment
            out.append((code, lines[i + 1]))
    return out


class _Entity:
    """One entity: its group codes, plus the vertices or attributes that follow it."""

    def __init__(self, kind: str):
        self.kind = kind
        self.tags: Pairs = []
        self.children: list[_Entity] = []

    def text(self, code: int, default: str = "") -> str:
        return next((v for c, v in self.tags if c == code), default)

    def num(self, code: int, default: float = 0.0) -> float:
        return next((_number(v) for c, v in self.tags if c == code), default)

    def flag(self, code: int) -> int:
        return int(self.num(code))

    def point(self, code: int = 10) -> Point:
        return self.num(code), self.num(code + 10)

    def points(self, code: int = 10) -> list[Point]:
        xs = [_number(v) for c, v in self.tags if c == code]
        ys = [_number(v) for c, v in self.tags if c == code + 10]
        return list(zip(xs, ys, strict=False))

    def base(self) -> Matrix:
        """Object coordinates to world: mirrored when the entity faces away from the viewer."""
        return MIRROR_X if self.num(230, 1.0) < 0 else IDENTITY


def _number(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise DxfError(f"This DXF file has a bad number: {text.strip()[:40]!r}.")
    return value


def _entities(tags: Pairs) -> list[_Entity]:
    out: list[_Entity] = []
    parent: _Entity | None = None
    current: _Entity | None = None
    for code, value in tags:
        if code == 0:
            kind = value.strip().upper()
            current = _Entity(kind)
            if kind == "SEQEND":
                parent = None
            elif parent is not None and kind in ("VERTEX", "ATTRIB"):
                parent.children.append(current)
            else:
                out.append(current)
                parent = current if kind in ("POLYLINE", "INSERT") else None
        elif current is not None:
            current.tags.append((code, value))
    return out


def _sections(tags: Pairs) -> dict[str, Pairs]:
    out: dict[str, Pairs] = {}
    name = None
    for i, (code, value) in enumerate(tags):
        if code == 0 and value.strip() == "SECTION":
            name = tags[i + 1][1].strip().upper() if i + 1 < len(tags) else None
            if name:
                out[name] = []
        elif code == 0 and value.strip() == "ENDSEC":
            name = None
        elif name:
            out[name].append((code, value))
    return out


def read_dxf(data: bytes) -> Drawing:
    """Read the visible model-space artwork of an ASCII DXF file."""
    sections = _sections(_tags(_decode(data)))
    if "ENTITIES" not in sections:
        raise DxfError("This is not a DXF drawing: it has no ENTITIES section.")
    return _Reader(sections).drawing


class _Reader:
    def __init__(self, sections: dict[str, Pairs]):
        self.drawing = Drawing()
        header = sections.get("HEADER", [])
        for (_, name), (_, value) in zip(header, header[1:], strict=False):
            if name.strip() == "$INSUNITS":
                self.drawing.units = int(_number(value))
        self.hidden_layers = {
            e.text(2).strip().lower() for e in _entities(sections.get("TABLES", []))
            if e.kind == "LAYER" and (e.num(62, 7) < 0 or e.flag(70) & 1)}
        self.blocks: dict[str, tuple[Point, list[_Entity]]] = {}
        block: list[_Entity] | None = None
        for e in _entities(sections.get("BLOCKS", [])):
            if e.kind == "BLOCK":
                block = []
                self.blocks[e.text(2).strip().lower()] = (e.point(), block)
            elif e.kind == "ENDBLK":
                block = None
            elif block is not None:
                block.append(e)
        self.add_all(_entities(sections["ENTITIES"]), IDENTITY, 0)

    def add_all(self, entities: list[_Entity], m: Matrix, depth: int) -> None:
        for e in entities:
            hidden = e.flag(60) or e.text(8).strip().lower() in self.hidden_layers
            if hidden or e.flag(67):   # invisible, on a hidden layer, or on a paper-space sheet
                continue
            if e.kind == "INSERT":
                self.insert(e, m, depth)
                continue
            reader = getattr(self, f"read_{e.kind.lower()}", None)
            if reader is None:
                self.drawing.skipped[e.kind] += 1
                continue
            for shape in reader(e):
                self.add(transform(shape, m))

    def add(self, shape: Shape) -> None:
        if shape["type"] in ("line", "poly"):
            pts = [p for i, p in enumerate(shape["points"]) if i == 0 or p != shape["points"][i - 1]]
            if shape["type"] == "poly" and len(pts) > 1 and pts[0] == pts[-1]:
                pts.pop()
            if len(pts) < 2:
                return
            shape["points"] = pts
            if len(pts) == 2:
                shape = {"type": "line", "points": pts}
        elif shape["type"] in ("circle", "arc") and shape["r"] <= 0:
            return
        if len(self.drawing.shapes) >= MAX_SHAPES:
            raise DxfError(f"This drawing has more than {MAX_SHAPES} shapes, which is too many for a symbol. "
                           "Export only the symbol itself.")
        self.drawing.shapes.append(shape)

    def insert(self, e: _Entity, m: Matrix, depth: int) -> None:
        name = e.text(2).strip().lower()
        if name not in self.blocks or depth >= MAX_BLOCK_DEPTH:
            self.drawing.skipped["INSERT"] += 1
            return
        shown = sum(1 for a in e.children if not a.flag(70) & 1)
        if shown:
            self.drawing.skipped["ATTRIB"] += shown
        (bx, by), entities = self.blocks[name]
        rot = _rotation(e.num(50))
        x, y = e.point()
        cols, rows = max(1, e.flag(70)), max(1, e.flag(71))
        if not entities:
            return
        if cols * rows > MAX_SHAPES:
            raise DxfError(f"A block in this drawing is repeated {cols * rows} times, which is too many for a symbol.")
        for i in range(cols):
            for j in range(rows):
                dx, dy = apply(rot, (i * e.num(44), j * e.num(45)))
                place = compose((1, 0, 0, 1, x + dx, y + dy), rot)
                place = compose(place, (e.num(41, 1), 0, 0, e.num(42, 1), 0, 0))
                place = compose(place, (1, 0, 0, 1, -bx, -by))
                self.add_all(entities, compose(m, compose(e.base(), place)), depth + 1)

    # -- one method per entity type, each returning shapes in world coordinates
    def read_line(self, e: _Entity) -> list[Shape]:
        return [{"type": "line", "points": [e.point(), e.point(11)]}]

    def read_circle(self, e: _Entity) -> list[Shape]:
        return [transform({"type": "circle", "center": e.point(), "r": e.num(40)}, e.base())]

    def read_arc(self, e: _Entity) -> list[Shape]:
        start = e.num(50)
        span = (e.num(51) - start) % 360 or 360
        return [transform({"type": "arc", "center": e.point(), "r": e.num(40), "start": start % 360, "span": span},
                          e.base())]

    def read_ellipse(self, e: _Entity) -> list[Shape]:
        ux, uy = e.point(11)
        ratio = e.num(40, 1) * (-1 if e.num(230, 1) < 0 else 1)
        start = math.degrees(e.num(41))
        span = (math.degrees(e.num(42, math.tau)) - start) % 360
        m = (ux, uy, -uy * ratio, ux * ratio, *e.point())
        if min(span, 360 - span) < 1e-3:
            return [transform({"type": "circle", "center": (0, 0), "r": 1}, m)]
        return [transform({"type": "arc", "center": (0, 0), "r": 1, "start": start, "span": span}, m)]

    def read_lwpolyline(self, e: _Entity) -> list[Shape]:
        vertices: list[tuple[float, float, float]] = []
        x, bulge = 0.0, 0.0
        for code, value in e.tags:
            if code == 10:
                x = _number(value)
            elif code == 20:
                vertices.append((x, _number(value), 0.0))
            elif code == 42 and vertices:
                bulge = _number(value)
                vertices[-1] = (*vertices[-1][:2], bulge)
        return [transform(s, e.base()) for s in _polyline(vertices, bool(e.flag(70) & 1))]

    def read_polyline(self, e: _Entity) -> list[Shape]:
        flags = e.flag(70)
        if flags & (16 | 64):   # a 3-D mesh
            self.drawing.skipped["POLYLINE"] += 1
            return []
        # Vertices flagged 16 only steer a fitted spline; they are not on the curve.
        vertices = [(*v.point(), v.num(42)) for v in e.children if v.kind == "VERTEX" and not v.flag(70) & 16]
        return [transform(s, e.base()) for s in _polyline(vertices, bool(flags & 1))]

    def read_spline(self, e: _Entity) -> list[Shape]:
        control, knots = e.points(10), [_number(v) for c, v in e.tags if c == 40]
        weights = [_number(v) for c, v in e.tags if c == 41]
        degree = e.flag(71)
        if degree >= 1 and len(control) > degree and len(knots) == len(control) + degree + 1:
            if len(control) > MAX_SHAPES or degree > 25:
                raise DxfError("This drawing has a curve that is too complex for a symbol.")
            points = _spline_points(control, knots, weights if len(weights) == len(control) else None, degree)
        else:
            points = e.points(11)
        closed = len(points) > 2 and bool(e.flag(70) & 1)
        return [{"type": "poly" if closed else "line", "points": points}] if len(points) > 1 else []

    def read_solid(self, e: _Entity) -> list[Shape]:
        a, b, c = e.point(10), e.point(11), e.point(12)
        d = (e.num(13, c[0]), e.num(23, c[1]))
        pts = [a, b, d, c] if d != c else [a, b, c]   # the last two corners are stored crossed over
        return [transform({"type": "poly", "points": pts, "fill": True}, e.base())]

    read_trace = read_solid

    def read_hatch(self, e: _Entity) -> list[Shape]:
        if not e.flag(70):   # a line pattern rather than a solid fill
            self.drawing.skipped["HATCH"] += 1
            return []
        loops = _hatch_loops(e.tags)
        if len(loops) != 1:   # islands would be filled in, hiding what is inside them
            self.drawing.skipped["HATCH"] += 1
            return []
        return [transform({"type": "poly", "points": loops[0], "fill": True}, e.base())]

    def read_text(self, e: _Entity) -> list[Shape]:
        text = _plain_text(e.text(1))
        height = e.num(40)
        if not text or height <= 0:
            return []
        halign, valign = e.flag(72), e.flag(73)
        at = e.point(11) if (halign or valign) and any(c == 11 for c, _ in e.tags) else e.point()
        if halign in (3, 5) and at != e.point():   # stretched between two points
            at = ((at[0] + e.num(10)) / 2, (at[1] + e.num(20)) / 2)
        anchor = {0: "l", 2: "r"}.get(halign, "c")
        # Symbol text is placed by its middle, DXF text by its baseline unless aligned otherwise.
        lift = 0.0 if halign == 4 or valign == 2 else -height / 2 if valign == 3 else height / 2
        up = apply(_rotation(e.num(50)), (0, lift))
        return [transform(_text((at[0] + up[0], at[1] + up[1]), text, height, anchor, e.num(50)), e.base())]

    def read_mtext(self, e: _Entity) -> list[Shape]:
        raw = "".join(v for c, v in e.tags if c in (1, 3))
        lines = [_plain_text(s) for s in _mtext_lines(raw)]
        height = e.num(40)
        if height <= 0 or not any(lines):
            return []
        angle = math.degrees(math.atan2(e.num(21), e.num(11))) if any(c == 11 for c, _ in e.tags) else e.num(50)
        attach = min(max(e.flag(71), 1), 9) - 1
        pitch = height * 5 / 3 * (e.num(44) or 1.0)
        block = height + pitch * (len(lines) - 1)
        top = {0: 0.0, 1: block / 2, 2: block}[attach // 3]
        x, y = e.point()
        out = []
        for i, line in enumerate(lines):
            if line:
                dx, dy = apply(_rotation(angle), (0, top - height / 2 - i * pitch))
                out.append(_text((x + dx, y + dy), line, height, "lcr"[attach % 3], angle))
        return out

    def _nothing(self, _e: _Entity) -> list[Shape]:
        return []

    read_viewport = _nothing

    def read_attdef(self, e: _Entity) -> list[Shape]:
        # Attribute templates (reference, value): the symbol editor has its own fields for these.
        if not e.flag(70) & 1:   # not an invisible one
            self.drawing.skipped["ATTRIB"] += 1
        return []


def _text(at: Point, text: str, height: float, anchor: str, angle: float) -> Shape:
    rad = math.radians(angle)
    return {"type": "text", "at": at, "text": text, "size": height, "anchor": anchor,
            "dir": (math.cos(rad), math.sin(rad))}


def _plain_text(text: str) -> str:
    text = re.sub(r"\\U\+([0-9A-Fa-f]{4})", lambda m: chr(int(m.group(1), 16)), text)
    for code, char in (("d", "°"), ("p", "±"), ("c", "Ø"), ("u", ""), ("o", ""), ("%", "%")):
        text = re.sub("%%" + code, char, text, flags=re.IGNORECASE)
    return text.strip()


def _mtext_lines(raw: str) -> list[str]:
    raw = raw.replace("\\\\", "\0").replace("\\{", "\1").replace("\\}", "\2").replace("\\~", " ")
    raw = re.sub(r"\\S([^;]*?)[\^#/]([^;]*?);", r"\1/\2", raw)      # stacked fraction
    raw = re.sub(r"\\[ACFfHQTWp][^;]*;", "", raw)                   # font, colour, height, ...
    raw = re.sub(r"\\[LlOoKk]", "", raw)                            # underline and the like
    raw = raw.replace("{", "").replace("}", "")
    return [s.replace("\0", "\\").replace("\1", "{").replace("\2", "}") for s in re.split(r"\\[PNX]|\n", raw)]


def _bulge_arc(p: Point, q: Point, bulge: float) -> Shape:
    """The arc from p to q; bulge is tan(angle / 4), positive for counter-clockwise."""
    k = (1 / bulge - bulge) / 4   # centre's distance left of the chord's middle, in chord lengths
    dx, dy = q[0] - p[0], q[1] - p[1]
    center = ((p[0] + q[0]) / 2 - dy * k, (p[1] + q[1]) / 2 + dx * k)
    first = p if bulge > 0 else q
    start = math.degrees(math.atan2(first[1] - center[1], first[0] - center[0])) % 360
    return {"type": "arc", "center": center, "r": math.dist(center, p), "start": start,
            "span": math.degrees(4 * math.atan(abs(bulge)))}


def _polyline(vertices: list[tuple[float, float, float]], closed: bool) -> list[Shape]:
    """A polyline's shapes: one line or polygon when it is straight, else its lines and arcs in turn."""
    pts = [(x, y) for x, y, _ in vertices]
    if len(pts) < 2:
        return []
    if all(abs(b) < 1e-6 for _, _, b in vertices):
        return [{"type": "poly" if closed and len(pts) > 2 else "line", "points": pts}]
    out: list[Shape] = []
    run = [pts[0]]
    ends = pts[1:] + (pts[:1] if closed else [])
    for (x, y, bulge), q in zip(vertices, ends, strict=False):
        if abs(bulge) < 1e-6 or (x, y) == q:
            run.append(q)
            continue
        if len(run) > 1:
            out.append({"type": "line", "points": run})
        out.append(_bulge_arc((x, y), q, bulge))
        run = [q]
    if len(run) > 1:
        out.append({"type": "line", "points": run})
    return out


def _spline_points(control: list[Point], knots: list[float], weights: list[float] | None, degree: int) -> list[Point]:
    w = weights or [1.0] * len(control)
    lo, hi = degree, len(control)
    spans = [k for k in range(lo, hi) if knots[k + 1] > knots[k]]
    if not spans or any(b < a for a, b in zip(knots, knots[1:], strict=False)):
        return []
    per_span = 1 if degree == 1 else max(2, min(12, 48 // len(spans)))
    out: list[Point] = []
    for k in spans:
        last = k == spans[-1]
        for i in range(per_span + last):
            t = knots[k] + (knots[k + 1] - knots[k]) * i / per_span
            d = [(control[j][0] * w[j], control[j][1] * w[j], w[j]) for j in range(k - degree, k + 1)]
            for r in range(1, degree + 1):     # de Boor's algorithm
                for j in range(degree, r - 1, -1):
                    left = knots[j + k - degree]
                    a = (t - left) / (knots[j + 1 + k - r] - left)
                    d[j] = tuple((1 - a) * u + a * v for u, v in zip(d[j - 1], d[j], strict=True))
            x, y, weight = d[degree]
            if weight:
                out.append((x / weight, y / weight))
    return out


def _hatch_loops(tags: Pairs) -> list[list[Point]]:
    """Outlines of a hatch. An outline with an ellipse or spline edge makes the result empty."""
    it = iter(tags)
    loops: list[list[Point]] = []

    def value(code: int) -> float:
        return next((_number(v) for c, v in it if c == code), 0.0)

    for _ in range(int(value(91))):
        kind = int(value(92))
        if kind & 2:      # a polyline
            has_bulge, _closed, count = value(72), value(73), int(value(93))
            vertices = []
            for _ in range(min(count, len(tags))):
                x, y = value(10), value(20)
                vertices.append((x, y, value(42) if has_bulge else 0.0))
            shapes = _polyline(vertices, True)
        else:
            shapes = []
            for _ in range(min(int(value(93)), len(tags))):
                edge = int(value(72))
                if edge == 1:
                    shapes.append({"type": "line", "points": [(value(10), value(20)), (value(11), value(21))]})
                elif edge == 2:
                    center, r = (value(10), value(20)), value(40)
                    start, end, ccw = value(50), value(51), value(73)
                    span = (end - start) % 360 or 360
                    shapes.append({"type": "arc", "center": center, "r": r,
                                   "start": start if ccw else -start, "span": span if ccw else -span})
                else:
                    return []
        loop: list[Point] = []
        for s in shapes:
            pts = _arc_points(s["center"], s["r"], s["start"], s["span"]) if s["type"] == "arc" else list(s["points"])
            if loop and math.dist(loop[-1], pts[-1]) < math.dist(loop[-1], pts[0]):
                pts.reverse()
            loop += pts
        if len(loop) > 2:
            loops.append(loop)
    return loops


# -- finding leads and a scale -----------------------------------------------------------
def _ends(g: Shape) -> list[Point]:
    if g["type"] == "line":
        return [g["points"][0], g["points"][-1]]
    if g["type"] == "arc" and g["span"] < 359.9:
        pts = _arc_points(g["center"], g["r"], g["start"], g["span"])
        return [pts[0], pts[-1]]
    return []


def _distance(g: Shape, p: Point) -> float:
    if g["type"] in ("line", "poly"):
        pts = g["points"] + (g["points"][:1] if g["type"] == "poly" else [])
        return min(_segment_distance(p, a, b) for a, b in zip(pts, pts[1:], strict=False))
    if g["type"] in ("circle", "arc"):
        (cx, cy), r = g["center"], g["r"]
        angle = math.degrees(math.atan2(p[1] - cy, p[0] - cx))
        if g["type"] == "arc" and (angle - g["start"]) % 360 > g["span"]:
            return min((math.dist(p, q) for q in _ends(g)), default=math.inf)
        return abs(math.hypot(p[0] - cx, p[1] - cy) - r)
    return math.inf


def _segment_distance(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def lead_ends(shapes: list[Shape]) -> list[Point]:
    """Likely pin positions: loose ends of horizontal or vertical lines, and of arcs, joined to the rest.

    A slanted line's loose end (an arrow's tail) and a single line or arc touching
    nothing at either end (a capacitor plate) are part of the drawing, not leads.
    """
    x0, y0, x1, y1 = extent(shapes)
    tol = 0.005 * max(x1 - x0, y1 - y0)
    out: list[Point] = []
    for g in shapes:
        ends = _ends(g)
        if not ends:
            continue
        others = [s for s in shapes if s is not g]
        loose = [p for p in ends if all(_distance(s, p) > tol for s in others)]
        if len(loose) == 2 and others and (g["type"] == "arc" or len(g["points"]) == 2):
            continue
        for p in loose:
            if g["type"] == "line":
                a, b = g["points"][:2] if p == ends[0] else g["points"][-2:]
                if min(abs(a[0] - b[0]), abs(a[1] - b[1])) > 0.02 * math.dist(a, b):
                    continue
            out.append(p)
    return out


def _off_grid(v: float) -> float:
    return abs(v - round(v / GRID) * GRID)


def _aligned(leads: list[Point], scale: float) -> tuple[Point, int]:
    """The lead that puts most leads on the grid when it is on the grid itself, and how many."""
    best, count = (0.0, 0.0), 0
    for ref in leads:
        n = sum(_off_grid((p[0] - ref[0]) * scale) <= PIN_TOLERANCE
                and _off_grid((p[1] - ref[1]) * scale) <= PIN_TOLERANCE for p in leads)
        if n > count:
            best, count = ref, n
    return best, count


def suggest_scale(drawing: Drawing) -> float:
    """Symbol units per drawing unit: a likely size with as many leads on the pin grid as possible."""
    longest = max(drawing.size())
    if longest <= 0:
        return 1.0
    leads = lead_ends(drawing.shapes)
    declared = UNIT_SCALES.get(drawing.units)
    options = ([declared] if declared else []) + list(COMMON_SCALES)
    likely = [s for s in options if LIKELY_SIZE[0] <= longest * s <= LIKELY_SIZE[1]]
    if not likely:
        return FALLBACK_SIZE / longest
    return max(likely, key=lambda s: _aligned(leads, s)[1])   # the first one wins a tie


# -- converting to symbol graphics ------------------------------------------------------
def to_symbol(drawing: Drawing, scale: float | None = None, rotation: int = 0, join: bool = True) -> Artwork:
    """Scale the drawing, turn it counter-clockwise by ``rotation`` degrees and centre it.

    It is shifted so that as many leads as possible end on the 10-unit pin grid.
    With ``join``, lines that meet end to end become one polyline or polygon.
    """
    if not drawing.shapes:
        raise DxfError("There is no artwork to import in this file.")
    scale = suggest_scale(drawing) if scale is None else scale
    shapes = [transform(g, compose(_rotation(rotation), (scale, 0, 0, scale, 0, 0))) for g in drawing.shapes]
    leads = lead_ends(shapes)
    ref, count = _aligned(leads, 1.0)
    on_grid = [p for p in leads
               if _off_grid(p[0] - ref[0]) <= PIN_TOLERANCE and _off_grid(p[1] - ref[1]) <= PIN_TOLERANCE]
    box = extent([{"type": "line", "points": on_grid}] if count > 1 else shapes)
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    if count:   # the grid-aligned shift nearest to centring it
        cx = ref[0] + round((cx - ref[0]) / GRID) * GRID
        cy = ref[1] + round((cy - ref[1]) / GRID) * GRID
    shapes = [transform(g, (1, 0, 0, 1, -cx, -cy)) for g in shapes]
    if join:
        shapes = join_lines(shapes)
    pins = {(round((x - cx) / GRID) * GRID, round((cy - y) / GRID) * GRID) for x, y in on_grid}
    graphics: list[Shape] = []
    for g in map(_symbol_graphic, shapes):
        if g is not None and g not in graphics:
            graphics.append(g)
    return Artwork(graphics, sorted(pins), len(leads) - len(on_grid), scale)


def _symbol_graphic(g: Shape) -> Shape | None:
    """Final form in the symbol file: y downwards, rounded. None if it shrank to nothing."""
    def pt(p: Point) -> list[float]:
        return [round_coord(p[0]), round_coord(-p[1])]

    t = g["type"]
    if t in ("line", "poly"):
        pts = [pt(p) for p in g["points"]]
        pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
        if t == "poly" and len(pts) > 3 and pts[0] == pts[-1]:
            pts.pop()
        if len(pts) < 2:
            return None
        if t == "line" or len(pts) < 3:
            return {"type": "line", "points": pts}
        return {"type": "poly", "points": pts, "fill": bool(g.get("fill"))}
    if t == "text":
        (x, y), (dx, dy), anchor = g["at"], g["dir"], g["anchor"]
        size = min(40, max(3, round(g["size"] / 0.72)))   # letter height to font size
        if abs(dx) < 0.7:   # symbol text is always upright, so keep the middle of sideways text in place
            half = 0.3 * size * len(g["text"]) * {"l": 1, "c": 0, "r": -1}[anchor]
            x, y, anchor = x + dx * half, y + dy * half, "c"
        elif dx < 0:
            anchor = {"l": "r", "r": "l"}.get(anchor, "c")
        return {"type": "text", "at": pt((x, y)), "text": g["text"], "size": size, "anchor": anchor}
    r = round_coord(g["r"])
    if r <= 0:
        return None
    if t == "circle":
        return {"type": "circle", "center": pt(g["center"]), "r": r, "fill": bool(g.get("fill"))}
    # Angles are counter-clockwise as seen on screen in both formats.
    return {"type": "arc", "center": pt(g["center"]), "r": r, "start": round_coord(g["start"]),
            "span": round_coord(g["span"])}


def join_lines(shapes: list[Shape], tol: float = 0.05) -> list[Shape]:
    """Join lines meeting end to end, where exactly two meet; a closed chain becomes a polygon."""
    nodes: list[Point] = []
    cells: dict[tuple[int, int], list[int]] = {}

    def node(p: Point) -> int:
        cx, cy = math.floor(p[0] / tol), math.floor(p[1] / tol)
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for n in cells.get((cx + i, cy + j), []):
                    if math.dist(nodes[n], p) <= tol:
                        return n
        nodes.append(p)
        cells.setdefault((cx, cy), []).append(len(nodes) - 1)
        return len(nodes) - 1

    lines = {i: (node(g["points"][0]), node(g["points"][-1])) for i, g in enumerate(shapes) if g["type"] == "line"}
    at: dict[int, list[int]] = {}
    for i, pair in lines.items():
        for n in pair:
            at.setdefault(n, []).append(i)
    # An arc ending where two lines meet makes that a junction, not a bend.
    for g in shapes:
        if g["type"] == "arc":
            for p in _ends(g):
                at.setdefault(node(p), []).append(-1)

    used: set[int] = set()

    def follow(i: int, n: int) -> tuple[list[Point], int]:
        """Points from line i's other end through node n and on, and the node where the chain stops."""
        used.add(i)
        pts = list(shapes[i]["points"])
        if lines[i][1] != n:
            pts.reverse()
        while len(at[n]) == 2:
            nxt = next((k for k in at[n] if k >= 0 and k not in used), None)
            if nxt is None or -1 in at[n]:
                break
            used.add(nxt)
            a, b = lines[nxt]
            more = shapes[nxt]["points"]
            pts += more[1:] if a == n else more[-2::-1]
            n = b if a == n else a
        return pts, n

    out: list[Shape] = []
    for i, g in enumerate(shapes):
        if i not in lines:
            out.append(g)
        elif i not in used:
            a, b = lines[i]
            pts, end = follow(i, b)
            if end != a:
                back, start = follow(i, a)
                pts = back[::-1] + pts[len(g["points"]):]
            else:
                start = a
            if start == end and len(pts) > 3:
                out.append({"type": "poly", "points": pts[:-1], "fill": False})
            else:
                out.append({"type": "line", "points": pts})
    return out
