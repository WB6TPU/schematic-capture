"""Symbol definitions and the symbol library.

A symbol is one JSON file. See docs/symbol-format.md for the full format.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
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
    needed_when: tuple[tuple[str, str], ...] = ()  # property values that put the pin to use; () = always

    def needed(self, props: dict[str, str]) -> bool:
        """Whether the pin must be connected on a part with these properties."""
        return all(props.get(key, "").strip().lower() == value.lower() for key, value in self.needed_when)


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
    base_id: str = ""  # library id this is a kept copy of; same as id for ordinary symbols
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if not self.base_id:
            self.base_id = self.id

    @property
    def is_kept_copy(self) -> bool:
        """A copy saved in a schematic that differs from the library's symbol of the same id."""
        return self.base_id != self.id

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
            needed = p.get("neededWhen", {})
            if not isinstance(needed, dict):
                raise SymbolError(f"{source}: pin {num}: neededWhen must map properties to values")
            pins.append(PinDef(num, str(p.get("name", num)), x, y, tuple((k, str(v)) for k, v in needed.items())))
        pinless = bool(d.get("pinless", False))
        if pinless and kind != "element":
            raise SymbolError(f"{source}: only an element symbol can be pinless")
        if pinless and pins:
            raise SymbolError(f"{source}: a pinless symbol cannot have pins")
        if not pins and not pinless:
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
            base_id=str(d.get("baseId", sid)),
            raw=d,
        )

    def to_dict(self) -> dict[str, Any]:
        return self.raw


def only_adds_options(old: dict[str, Any], new: dict[str, Any]) -> bool:
    """True when a placed part can move from ``old`` to ``new`` and work exactly as before.

    ``new`` may differ in the description, in property labels and choices, and in
    extra properties that are blank until the user sets them. It may also have extra
    pins that are only needed for a property value the user has yet to choose
    (``neededWhen``), with the graphics for them.
    """
    def fixed(d: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in d.items() if k not in ("id", "baseId", "description", "props", "pins", "graphics")}

    def core(p: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in p.items() if k not in ("label", "choices")}

    if fixed(old) != fixed(new):
        return False
    old_pins, new_pins = old.get("pins", []), new.get("pins", [])
    if any(p not in new_pins for p in old_pins) or any(not p.get("neededWhen") for p in new_pins if p not in old_pins):
        return False
    old_art, new_art = old.get("graphics", []), new.get("graphics", [])
    if old_art != new_art and (len(old_pins) == len(new_pins) or any(g not in new_art for g in old_art)):
        return False
    before = {p["key"]: core(p) for p in old.get("props", [])}
    after = {p["key"]: core(p) for p in new.get("props", [])}
    if any(after.get(key) != p for key, p in before.items()):
        return False
    added = [p for key, p in after.items() if key not in before]
    return not any(p.get("default") or p.get("required") or p.get("show") for p in added)


class SymbolLibrary:
    """All symbols available to the editor, keyed by id."""

    def __init__(self) -> None:
        self._symbols: dict[str, SymbolDef] = {}
        self.errors: list[str] = []
        self.paths: dict[str, Path] = {}  # symbol id -> file it was loaded from

    def add(self, sym: SymbolDef) -> None:
        self._symbols[sym.id] = sym

    def load_file(self, path: Path) -> SymbolDef:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        sym = SymbolDef.from_dict(data, source=path.name)
        self.add(sym)
        self.paths[sym.id] = Path(path)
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

    def keep_copy(self, data: dict[str, Any]) -> str:
        """Register a schematic's own copy of a symbol under a private id and return that id.

        Used when a schematic's saved symbol differs from the library's current
        one, so the schematic keeps drawing and netlisting exactly as it was.
        The copy is hidden from the palette.
        """
        base = str(data.get("baseId", data["id"]))
        body = {k: v for k, v in data.items() if k not in ("id", "baseId")}
        digest = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()[:8]
        vid = f"{base}@{digest}"
        if vid not in self._symbols:
            self.add(SymbolDef.from_dict({**body, "id": vid, "baseId": base}, source=f"saved copy of {base}"))
        return vid

    def replace_contents(self, other: SymbolLibrary) -> None:
        """Take over another library's symbols in place (for reloading)."""
        self._symbols = dict(other._symbols)
        self.paths = dict(other.paths)
        self.errors = list(other.errors)

    def __contains__(self, sid: str) -> bool:
        return sid in self._symbols

    def __iter__(self):
        return iter(self._symbols.values())

    def __len__(self) -> int:
        return len(self._symbols)

    def categories(self) -> dict[str, list[SymbolDef]]:
        out: dict[str, list[SymbolDef]] = {}
        for s in sorted(self._symbols.values(), key=lambda s: (s.category, s.name)):
            if s.is_kept_copy:
                continue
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


SYMBOL_ID_RE = re.compile(r"^[A-Za-z0-9_\-]+$")


def is_builtin_file(path: Path) -> bool:
    return Path(path).resolve().parent == BUILTIN_LIBRARY_DIR


def custom_copy(src: SymbolDef, new_id: str) -> dict[str, Any]:
    """Symbol data for a user's own version of ``src``, under the Custom category.

    It keeps the original's part type, so simulators treat it as the same part."""
    data = {k: v for k, v in copy.deepcopy(src.to_dict()).items() if k != "baseId"}
    data.update(id=new_id, name=f"{src.name} (custom)", category="Custom")
    if src.is_element:
        data.setdefault("netlist", {}).setdefault("type", src.base_id)
    return data


def write_editable_copy(lib: SymbolLibrary, sid: str, new_id: str, folder: Path) -> Path:
    """Copy symbol ``sid`` to ``folder/<new_id>.json`` as a new symbol under the
    Custom category, ready to edit in a text editor. Returns the new file."""
    if not SYMBOL_ID_RE.match(new_id):
        raise SymbolError(f"'{new_id}' is not a valid symbol id (use letters, digits, _ and -)")
    if new_id in lib:
        raise SymbolError(f"a symbol with id '{new_id}' already exists")
    data = custom_copy(lib.get(sid), new_id)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{new_id}.json"
    if path.exists():
        raise SymbolError(f"{path} already exists")
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
