"""Symbol definitions and the symbol library.

A symbol is one JSON file. See docs/symbol-format.md for the full format.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .geometry import GRID

GRAPHIC_TYPES = {"line", "poly", "rect", "circle", "arc", "text"}
SYMBOL_KINDS = {"element", "ground", "label"}


class SymbolError(ValueError):
    pass


@dataclass(frozen=True)
class PinDef:
    number: int
    name: str
    x: int
    y: int


@dataclass(frozen=True)
class PropDef:
    key: str
    label: str
    default: str = ""
    unit: str = ""
    required: bool = False
    numeric: bool = False
    show: bool = False
    choices: tuple[str, ...] = ()


@dataclass
class SymbolDef:
    id: str
    name: str
    category: str
    ref_prefix: str
    kind: str
    graphics: list[dict[str, Any]]
    pins: list[PinDef]
    props: list[PropDef]
    netlist: dict[str, Any]
    label_at: tuple[int, int]
    description: str = ""
    tag: str = ""  # short type marker shown with the labels, e.g. "PIN"
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    def pin(self, number: int) -> PinDef:
        for p in self.pins:
            if p.number == number:
                return p
        raise KeyError(number)

    def prop(self, key: str) -> PropDef | None:
        for p in self.props:
            if p.key == key:
                return p
        return None

    def default_props(self) -> dict[str, str]:
        return {p.key: p.default for p in self.props}

    @property
    def is_element(self) -> bool:
        return self.kind == "element"

    @classmethod
    def from_dict(cls, d: dict[str, Any], source: str = "<dict>") -> SymbolDef:
        def need(key: str) -> Any:
            if key not in d:
                raise SymbolError(f"{source}: missing '{key}'")
            return d[key]

        sid = need("id")
        kind = d.get("kind", "element")
        if kind not in SYMBOL_KINDS:
            raise SymbolError(f"{source}: unknown kind '{kind}'")
        pins: list[PinDef] = []
        seen: set[int] = set()
        for i, p in enumerate(need("pins")):
            try:
                num = int(p["number"])
                x, y = (int(v) for v in p["at"])
            except (KeyError, TypeError, ValueError) as exc:
                raise SymbolError(f"{source}: pin {i} is malformed ({exc})") from exc
            if x % GRID or y % GRID:
                raise SymbolError(f"{source}: pin {num} at ({x}, {y}) is off the {GRID}-unit grid")
            if num in seen:
                raise SymbolError(f"{source}: duplicate pin number {num}")
            seen.add(num)
            pins.append(PinDef(num, str(p.get("name", num)), x, y))
        if not pins:
            raise SymbolError(f"{source}: a symbol needs at least one pin")
        graphics = list(d.get("graphics", []))
        for g in graphics:
            if g.get("type") not in GRAPHIC_TYPES:
                raise SymbolError(f"{source}: unknown graphic type {g.get('type')!r}")
        props = []
        for p in d.get("props", []):
            if "key" not in p:
                raise SymbolError(f"{source}: property without 'key'")
            props.append(
                PropDef(
                    key=p["key"],
                    label=p.get("label", p["key"]),
                    default=str(p.get("default", "")),
                    unit=p.get("unit", ""),
                    required=bool(p.get("required", False)),
                    numeric=bool(p.get("numeric", False)),
                    show=bool(p.get("show", False)),
                    choices=tuple(p.get("choices", ())),
                )
            )
        label_at = tuple(d.get("labelAt", (15, -10)))
        return cls(
            id=sid,
            name=d.get("name", sid),
            category=d.get("category", "Misc"),
            ref_prefix=d.get("refPrefix", "X" if kind == "element" else "#"),
            kind=kind,
            graphics=graphics,
            pins=pins,
            props=props,
            netlist=dict(d.get("netlist", {})),
            label_at=(int(label_at[0]), int(label_at[1])),
            description=d.get("description", ""),
            tag=d.get("tag", ""),
            raw=d,
        )

    def to_dict(self) -> dict[str, Any]:
        return self.raw


class SymbolLibrary:
    """All symbols available to the editor, keyed by id."""

    def __init__(self) -> None:
        self._symbols: dict[str, SymbolDef] = {}
        self.errors: list[str] = []

    def add(self, sym: SymbolDef) -> None:
        self._symbols[sym.id] = sym

    def load_file(self, path: Path) -> SymbolDef:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        sym = SymbolDef.from_dict(data, source=path.name)
        self.add(sym)
        return sym

    def load_data(self, files: dict[str, dict[str, Any]]) -> None:
        """Load symbols already read into memory, keyed by file name."""
        for name, data in sorted(files.items()):
            try:
                self.add(SymbolDef.from_dict(data, source=name))
            except SymbolError as exc:
                self.errors.append(f"{name}: {exc}")

    def load_dir(self, folder: Path) -> None:
        for path in sorted(Path(folder).glob("*.json")):
            try:
                self.load_file(path)
            except (OSError, json.JSONDecodeError, SymbolError) as exc:
                self.errors.append(f"{path.name}: {exc}")

    def get(self, sid: str) -> SymbolDef:
        return self._symbols[sid]

    def __contains__(self, sid: str) -> bool:
        return sid in self._symbols

    def __iter__(self):
        return iter(self._symbols.values())

    def __len__(self) -> int:
        return len(self._symbols)

    def categories(self) -> dict[str, list[SymbolDef]]:
        out: dict[str, list[SymbolDef]] = {}
        for s in sorted(self._symbols.values(), key=lambda s: (s.category, s.name)):
            out.setdefault(s.category, []).append(s)
        return out


BUILTIN_LIBRARY_DIR = Path(__file__).resolve().parent.parent / "library"
# The single-file build (tools/build_single_file.py) sets this to the library's
# JSON files, keyed by file name, so no library folder is needed next to it.
BUILTIN_SYMBOLS: dict[str, dict[str, Any]] | None = None


def load_builtin_library(extra_dirs: list[Path] | None = None) -> SymbolLibrary:
    lib = SymbolLibrary()
    if BUILTIN_SYMBOLS is not None:
        lib.load_data(BUILTIN_SYMBOLS)
    else:
        lib.load_dir(BUILTIN_LIBRARY_DIR)
    for d in extra_dirs or []:
        lib.load_dir(d)
    return lib
