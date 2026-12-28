"""Net extraction, electrical checks and the neutral Circuit model.

Connection rules:

* Two wire segments connect when they share an end point, or when the end of
  one lies on the other (a T-junction).
* A pin connects to a wire when the pin sits on an end of that wire, or when
  the pin sits exactly on another pin.
* A wire that merely crosses another wire, or passes over a pin, does not
  connect.
* Ground symbols put their net on node ``0``; net labels and power symbols
  join every net with the same name.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .geometry import Point, point_on_segment
from .model import Schematic, SymbolSource
from .modes import GENERAL, SymbolMode
from .refdes import duplicate_refdes
from .values import is_valid_value

GROUND = "0"


class _UnionFind:
    def __init__(self) -> None:
        self.parent: dict[Any, Any] = {}

    def add(self, x: Any) -> None:
        self.parent.setdefault(x, x)

    def find(self, x: Any) -> Any:
        self.add(x)
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a: Any, b: Any) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


@dataclass
class PinRef:
    component_id: str
    refdes: str
    pin: int
    pin_name: str
    position: Point


@dataclass
class Net:
    name: str
    pins: list[PinRef] = field(default_factory=list)
    points: set[Point] = field(default_factory=set)
    wire_ids: set[str] = field(default_factory=set)
    label_names: set[str] = field(default_factory=set)
    is_ground: bool = False


@dataclass
class Element:
    """One circuit element as handed to netlist writers and solvers."""

    component_id: str
    refdes: str
    symbol_id: str
    ref_prefix: str
    pins: list[tuple[int, str, str]]  # (pin number, pin name, net name)
    props: dict[str, str]
    netlist: dict[str, Any]

    def net_of(self, pin_number: int) -> str:
        for num, _name, net in self.pins:
            if num == pin_number:
                return net
        raise KeyError(pin_number)

    def to_dict(self) -> dict[str, Any]:
        return {
            "refdes": self.refdes,
            "type": self.netlist.get("type") or self.symbol_id,
            "pins": [{"number": n, "name": nm, "net": net} for n, nm, net in self.pins],
            "props": dict(self.props),
        }


@dataclass
class Circuit:
    title: str
    elements: list[Element]
    nets: dict[str, Net]
    directives: str = ""
    model_files: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "ground": GROUND,
            "nets": sorted(self.nets),
            "elements": [e.to_dict() for e in self.elements],
            "directives": self.directives,
            "modelFiles": list(self.model_files),
        }


@dataclass
class Issue:
    severity: str  # "error" | "warning"
    message: str
    location: Point | None = None
    item_ids: tuple[str, ...] = ()

    def __str__(self) -> str:
        return f"{self.severity}: {self.message}"


_SAFE = re.compile(r"[^A-Za-z0-9_+\-.]")


def sanitize_net_name(name: str) -> str:
    return _SAFE.sub("_", name.strip()) or "unnamed"


def _natural_key(ref: str) -> tuple:
    parts = re.split(r"(\d+)", ref)
    return tuple(int(p) if p.isdigit() else p for p in parts)


@dataclass
class Connectivity:
    nets: list[Net]
    pin_net: dict[tuple[str, int], Net]
    junctions: list[Point]
    unconnected_pins: set[tuple[str, int]]

    def missing_pins(self, sch: Schematic, symbols: SymbolSource) -> set[tuple[str, int]]:
        """Unconnected pins that the part needs with its present properties."""
        def needed(comp_id: str, number: int) -> bool:
            comp = sch.components[comp_id]
            sym = symbols.get(comp.symbol_id)
            return sym.pin(number).needed({**sym.default_props(), **comp.props})
        return {(c, n) for c, n in self.unconnected_pins if needed(c, n)}


def extract(sch: Schematic, symbols: SymbolSource) -> Connectivity:
    """Group every touching pin and wire into nets and name them."""
    uf = _UnionFind()
    wires = list(sch.wires.values())

    # how many things meet at each point, for junction dots
    degree: dict[Point, int] = {}      # everything touching a point
    dot_degree: dict[Point, int] = {}  # wires and element pins only (junction dots)

    def bump(p: Point, n: int = 1, dot: bool = True) -> None:
        degree[p] = degree.get(p, 0) + n
        if dot:
            dot_degree[p] = dot_degree.get(p, 0) + n

    for w in wires:
        uf.union(("pt", w.a), ("pt", w.b))
        uf.add(("wire", w.id))
        uf.union(("wire", w.id), ("pt", w.a))
        bump(w.a)
        bump(w.b)

    # T-junctions: a wire end lying inside another wire
    for w in wires:
        for end in (w.a, w.b):
            for other in wires:
                if other.id != w.id and point_on_segment(end, other.a, other.b, interior_only=True):
                    uf.union(("pt", end), ("pt", other.a))
                    bump(end, 2)

    pin_refs: list[tuple[PinRef, str]] = []  # (pin, symbol kind)
    optional: set[tuple[str, int]] = set()  # pins that are only needed for some property values
    labels: dict[str, list[tuple[str, int]]] = {}
    has_ground = False
    for comp in sch.components.values():
        sym = symbols.get(comp.symbol_id)
        for pdef in sym.pins:
            pos = comp.pin_position(sym, pdef.number)
            key = ("pin", comp.id, pdef.number)
            uf.union(key, ("pt", pos))
            bump(pos, dot=sym.is_element)
            pin_refs.append((PinRef(comp.id, comp.refdes, pdef.number, pdef.name, pos), sym.kind))
            if pdef.needed_when:
                optional.add((comp.id, pdef.number))
        if sym.kind == "ground":
            has_ground = True
            uf.union(("pin", comp.id, sym.pins[0].number), ("name", GROUND))
        elif sym.kind == "label":
            name = sanitize_net_name(comp.props.get("net", ""))
            labels.setdefault(name, []).append((comp.id, sym.pins[0].number))
            uf.union(("pin", comp.id, sym.pins[0].number), ("name", name))

    # Collect groups
    groups: dict[Any, Net] = {}

    def group(node: Any) -> Net:
        root = uf.find(node)
        if root not in groups:
            groups[root] = Net(name="")
        return groups[root]

    for w in wires:
        g = group(("wire", w.id))
        g.wire_ids.add(w.id)
        g.points.update((w.a, w.b))
    for pin, kind in pin_refs:
        g = group(("pin", pin.component_id, pin.pin))
        g.points.add(pin.position)
        if kind == "element":
            g.pins.append(pin)
    for name in labels:
        group(("name", name)).label_names.add(name)
    if has_ground:
        group(("name", GROUND)).is_ground = True

    nets = [g for g in groups.values() if g.pins or g.wire_ids or g.label_names or g.is_ground]

    # Name nets: ground, then labels, then stable positional auto names.
    unnamed: list[Net] = []
    for net in nets:
        if net.is_ground:
            net.name = GROUND
        elif net.label_names:
            net.name = sorted(net.label_names)[0]
        else:
            unnamed.append(net)
    # An optional pin left open comes last, so adding one to a symbol does not renumber
    # the nets of schematics (and results or sweeps that refer to them) made before.
    def open_option(n: Net) -> bool:
        return not n.wire_ids and len(n.pins) == 1 and (n.pins[0].component_id, n.pins[0].pin) in optional

    unnamed.sort(key=lambda n: (open_option(n), min(((p[1], p[0]) for p in n.points), default=(0, 0))))
    taken = {n.name for n in nets if n.name}
    counter = 0
    for net in unnamed:
        while True:
            counter += 1
            name = f"N{counter:03d}"
            if name not in taken:
                break
        net.name = name

    pin_net: dict[tuple[str, int], Net] = {}
    for net in nets:
        for p in net.pins:
            pin_net[(p.component_id, p.pin)] = net

    # Unconnected pins: nothing else (pin or wire) touches the pin's point.
    unconnected: set[tuple[str, int]] = set()
    for pin, _kind in pin_refs:
        if degree.get(pin.position, 0) <= 1:
            unconnected.add((pin.component_id, pin.pin))

    junctions = sorted(p for p, d in dot_degree.items() if d >= 3 and _has_wire_at(p, wires))
    return Connectivity(nets=nets, pin_net=pin_net, junctions=junctions, unconnected_pins=unconnected)


def _has_wire_at(p: Point, wires) -> bool:
    return any(point_on_segment(p, w.a, w.b) for w in wires)


@dataclass(frozen=True)
class Crossing:
    """Two wires that cross without connecting: ``horizontal`` passes ``vertical`` at ``point``."""

    point: Point
    horizontal: str  # wire id
    vertical: str    # wire id


def wire_crossings(wires) -> list[Crossing]:
    """Points where a horizontal and a vertical wire cross without connecting.

    The point must lie strictly inside both wires, and no wire may end there
    (a wire end there would join them, and gets a junction dot instead).
    Used to draw hops over crossings; it has no electrical meaning.
    """
    wires = list(wires)
    horiz = [w for w in wires if w.y1 == w.y2 and w.x1 != w.x2]
    vert = [w for w in wires if w.x1 == w.x2 and w.y1 != w.y2]
    if not horiz or not vert:
        return []
    ends = {p for w in wires for p in (w.a, w.b)}
    out = []
    for h in horiz:
        hx0, hx1 = sorted((h.x1, h.x2))
        for v in vert:
            vy0, vy1 = sorted((v.y1, v.y2))
            p = (v.x1, h.y1)
            if hx0 < p[0] < hx1 and vy0 < p[1] < vy1 and p not in ends:
                out.append(Crossing(p, h.id, v.id))
    out.sort(key=lambda c: (c.point[1], c.point[0], c.horizontal, c.vertical))
    return out


def build_circuit(sch: Schematic, symbols: SymbolSource, conn: Connectivity | None = None) -> Circuit:
    conn = conn or extract(sch, symbols)
    elements: list[Element] = []
    for comp in sch.components.values():
        sym = symbols.get(comp.symbol_id)
        if not sym.is_element:
            continue
        pins = []
        for pdef in sym.pins:
            net = conn.pin_net.get((comp.id, pdef.number))
            pins.append((pdef.number, pdef.name, net.name if net else "?"))
        props = sym.default_props()
        props.update(comp.props)
        elements.append(
            Element(
                component_id=comp.id,
                refdes=comp.refdes,
                symbol_id=sym.base_id,
                ref_prefix=sym.ref_prefix,
                pins=pins,
                props=props,
                netlist=sym.netlist,
            )
        )
    elements.sort(key=lambda e: _natural_key(e.refdes))
    return Circuit(
        title=sch.title,
        elements=elements,
        nets={n.name: n for n in conn.nets},
        directives=sch.directives,
        model_files=list(sch.model_files),
    )


NO_GROUND = "No ground symbol: SPICE and most solvers need a node 0."


def check(sch: Schematic, symbols: SymbolSource, conn: Connectivity | None = None,
          mode: SymbolMode = GENERAL) -> list[Issue]:
    """Electrical rule checks run before netlist export, and parts the mode's simulator cannot use."""
    conn = conn or extract(sch, symbols)
    issues: list[Issue] = []
    comps = sch.components

    elements = [c for c in comps.values() if symbols.get(c.symbol_id).is_element]
    if not elements:
        issues.append(Issue("warning", "The schematic has no circuit elements."))
        return issues

    for ref in sorted(duplicate_refdes(sch)):
        ids = tuple(c.id for c in comps.values() if c.refdes == ref)
        first = comps[ids[0]]
        issues.append(Issue("error", f"Reference designator {ref} is used more than once.", (first.x, first.y), ids))

    for comp in elements:
        sym = symbols.get(comp.symbol_id)
        if not comp.refdes:
            issues.append(Issue("error", f"A {sym.name} has no reference designator.", (comp.x, comp.y), (comp.id,)))
        for pdef in sym.props:
            val = comp.props.get(pdef.key, pdef.default).strip()
            if pdef.required and not val:
                issues.append(Issue("error", f"{comp.refdes}: {pdef.label} is empty.", (comp.x, comp.y), (comp.id,)))
            elif val and pdef.numeric and not is_valid_value(val):
                issues.append(
                    Issue("error", f"{comp.refdes}: {pdef.label} '{val}' is not a number.", (comp.x, comp.y), (comp.id,))
                )

    for comp in elements:
        sym = symbols.get(comp.symbol_id)
        if not mode.supports(sym, comp.props):
            issues.append(Issue("warning", f"{comp.refdes or 'A part'} ({sym.name}) is not supported by {mode.name}.",
                                (comp.x, comp.y), (comp.id,)))

    for comp_id, pin in sorted(conn.missing_pins(sch, symbols)):
        comp = comps[comp_id]
        sym = symbols.get(comp.symbol_id)
        label = comp.refdes or sym.name
        pos = comp.pin_position(sym, pin)
        issues.append(Issue("warning", f"{label} pin {sym.pin(pin).name} is not connected.", pos, (comp_id,)))

    for net in conn.nets:
        if len(net.pins) == 1 and (net.pins[0].component_id, net.pins[0].pin) not in conn.unconnected_pins:
            p = net.pins[0]
            issues.append(
                Issue("warning", f"Net {net.name} connects to only one pin ({p.refdes} pin {p.pin_name}).", p.position, (p.component_id,))
            )
        if len(net.label_names) > 1:
            issues.append(Issue("warning", f"Net {net.name} has several names: {', '.join(sorted(net.label_names))}."))

    if not any(n.is_ground for n in conn.nets):
        issues.append(Issue("error", NO_GROUND))
    return issues
