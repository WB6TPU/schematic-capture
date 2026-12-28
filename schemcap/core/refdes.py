"""Reference designator numbering."""

from __future__ import annotations

import re
from collections import Counter

from .model import Component, Schematic, SymbolSource
from .modes import part_type

_REF = re.compile(r"^(?P<prefix>.*?)(?P<num>\d+)$")


def split_refdes(refdes: str) -> tuple[str, int | None]:
    m = _REF.match(refdes)
    if not m:
        return refdes, None
    return m.group("prefix"), int(m.group("num"))


def next_refdes(sch: Schematic, prefix: str, reserved: set[str] | None = None) -> str:
    """Prefix plus one more than the highest number in use (gaps are kept)."""
    highest = 0
    used = {c.refdes for c in sch.components.values()} | (reserved or set())
    for ref in used:
        p, n = split_refdes(ref)
        if p == prefix and n is not None:
            highest = max(highest, n)
    return f"{prefix}{highest + 1}"


def duplicate_refdes(sch: Schematic) -> set[str]:
    counts = Counter(c.refdes for c in sch.components.values() if c.refdes)
    return {r for r, n in counts.items() if n > 1}


def match_port_number(comp: Component, symbols: SymbolSource) -> None:
    """Give an RF port the number in its reference: P3 is port 3. Other parts are left alone."""
    number = split_refdes(comp.refdes)[1]
    if number and "num" in comp.props and part_type(symbols.get(comp.symbol_id)) == "rfport":
        comp.props["num"] = str(number)


def rename(comp: Component, refdes: str, symbols: SymbolSource) -> None:
    """Change a part's refdes. An RF port's number follows, unless it already
    differed from the old reference, which means the user typed their own."""
    old = split_refdes(comp.refdes)[1]
    follows = old is not None and comp.props.get("num") == str(old)
    comp.refdes = refdes
    if follows:
        match_port_number(comp, symbols)


def annotate(sch: Schematic, symbols: SymbolSource) -> dict[str, str]:
    """Renumber every element top to bottom, then left to right, per prefix.

    Returns a map of component id -> new refdes. Non-element symbols (ground,
    labels) are left alone. RF port numbers follow, as in :func:`rename`.
    """
    by_prefix: dict[str, list] = {}
    for comp in sch.components.values():
        sym = symbols.get(comp.symbol_id)
        if not sym.is_element:
            continue
        by_prefix.setdefault(sym.ref_prefix, []).append(comp)
    changes: dict[str, str] = {}
    for prefix, comps in by_prefix.items():
        comps.sort(key=lambda c: (c.y, c.x))
        for i, comp in enumerate(comps, start=1):
            new = f"{prefix}{i}"
            if comp.refdes != new:
                changes[comp.id] = new
                rename(comp, new, symbols)
    return changes
