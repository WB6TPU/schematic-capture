"""Save and load .schx schematic files (JSON)."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .model import Schematic
from .symbols import SymbolDef, SymbolLibrary, only_eases_editing

FORMAT = "schemcap-schematic"
VERSION = 1
EXTENSION = ".schx"


class FileFormatError(ValueError):
    pass


# version -> function upgrading a dict from that version to version + 1
UPGRADES: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {}


def to_document(sch: Schematic, library: SymbolLibrary) -> dict[str, Any]:
    used = sorted({c.symbol_id for c in sch.components.values()})
    doc = {"format": FORMAT, "version": VERSION, **sch.to_dict()}
    doc["symbols"] = {sid: library.get(sid).to_dict() for sid in used if sid in library}
    return doc


def dumps(sch: Schematic, library: SymbolLibrary) -> str:
    return json.dumps(to_document(sch, library), indent=2, ensure_ascii=False) + "\n"


def save(sch: Schematic, library: SymbolLibrary, path: str | os.PathLike) -> None:
    """Write atomically so a crash never leaves a half-written file."""
    path = Path(path)
    text = dumps(sch, library)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def loads(text: str, library: SymbolLibrary) -> tuple[Schematic, list[str]]:
    """Parse a schematic. Returns (schematic, warnings).

    Symbols missing from the library are taken from the copies embedded in
    the file and added to the library for this session. Where the library's
    symbol differs from the file's copy, the schematic keeps the file's copy
    (see :meth:`SymbolLibrary.keep_copy`), unless the difference only helps with
    editing, such as a new drop-down list: then the part moves to the library's.
    """
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        raise FileFormatError(f"not a valid JSON file: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise FileFormatError("not a schemcap schematic file")
    version = int(doc.get("version", 0))
    if version > VERSION:
        raise FileFormatError(f"file version {version} is newer than this program supports ({VERSION})")
    while version < VERSION:
        if version not in UPGRADES:
            raise FileFormatError(f"cannot upgrade file version {version}")
        doc = UPGRADES[version](doc)
        version += 1

    warnings: list[str] = []
    renamed: dict[str, str] = {}
    changed: list[str] = []
    for sid, sdict in doc.get("symbols", {}).items():
        base = str(sdict.get("baseId", sid))
        if base in library and library.get(base).to_dict() != sdict \
                and only_eases_editing(sdict, library.get(base).to_dict()):
            renamed[sid] = base
        elif sid not in library and "baseId" in sdict:
            library.add(SymbolDef.from_dict(sdict, source=f"saved copy of {sdict['baseId']}"))
            changed.append(str(sdict["baseId"]))
        elif sid not in library:
            library.add(SymbolDef.from_dict(sdict, source=f"embedded {sid}"))
            warnings.append(f"Symbol '{sid}' is not in the library; using the copy saved in the file.")
        elif library.get(sid).to_dict() != sdict:
            # The library's symbol has changed since this file was saved: keep the file's copy.
            renamed[sid] = library.keep_copy(sdict)
            changed.append(sid)
    if changed:
        warnings.append("These symbols have changed in the library since the file was saved; the schematic "
                        "keeps its saved versions (new parts you place use the library's): " + ", ".join(sorted(set(changed))))
    sch = Schematic.from_dict(doc)
    for comp in sch.components.values():
        comp.symbol_id = renamed.get(comp.symbol_id, comp.symbol_id)
    missing = sorted({c.symbol_id for c in sch.components.values() if c.symbol_id not in library})
    if missing:
        raise FileFormatError(f"unknown symbols: {', '.join(missing)}")
    return sch, warnings


def load(path: str | os.PathLike, library: SymbolLibrary) -> tuple[Schematic, list[str]]:
    with open(path, encoding="utf-8") as fh:
        return loads(fh.read(), library)
