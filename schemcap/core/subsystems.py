"""Subsystem blocks: schematics used as blocks in other schematics.

A subsystem symbol names a schematic in its ``file`` property. The JSON circuit
keeps that name as it is, and the RF simulator reads ``name.json`` for
``name.schx``, so every sub-schematic has to be exported beside its ``.schx``.
"""

from __future__ import annotations

from pathlib import Path

from . import fileio
from .netlist import NO_GROUND, Circuit, build_circuit, check
from .symbols import SymbolLibrary
from .writers import get_writer


class SubsystemError(ValueError):
    pass


def schematic_paths(circuit: Circuit, folder: Path) -> list[tuple[str, Path]]:
    """(refdes, path) of each ``.schx`` the circuit uses as a subsystem. A name without
    an extension means ``.schx``; a ``.json`` name is a finished export and is left alone."""
    out = []
    for el in circuit.elements:
        name = el.props.get("file", "").strip()
        suffix = Path(name).suffix.lower()
        if not name or not (suffix == ".schx" or (not suffix and el.symbol_id.startswith("subsys"))):
            continue
        path = Path(name) if Path(name).is_absolute() else folder / name
        out.append((el.refdes, path if suffix else path.with_suffix(".schx")))
    return out


def export_subsystems(circuit: Circuit, folder: Path, library: SymbolLibrary,
                      top: Path | None = None) -> list[Path]:
    """Write ``name.json`` for every sub-schematic below ``circuit``, at any depth.

    ``folder`` is where the circuit's own schematic lives and ``top`` its path. Files
    that would not change are not rewritten. Returns the JSON path of each one."""
    done: dict[Path, Path] = {}
    _export(circuit, Path(folder), library, done, (Path(top).resolve(),) if top else ())
    return list(done.values())


def _export(circuit, folder, library, done, stack) -> None:
    for refdes, path in schematic_paths(circuit, folder):
        path = path.resolve()
        if path in stack:
            raise SubsystemError(f"{refdes}: {path.name} contains itself")
        if path in done:
            continue
        # with no .schx, an exported .json by itself will do
        if not path.exists():
            if path.with_suffix(".json").exists():
                continue
            raise SubsystemError(f"{refdes}: {path} was not found")
        try:
            sch, _ = fileio.load(path, library)
            # a chain of signal-flow blocks has no ground, and needs none
            errors = [i.message for i in check(sch, library) if i.severity == "error" and i.message != NO_GROUND]
            sub = build_circuit(sch, library)
            text = get_writer("json").write(sub)
        except (ValueError, KeyError, OSError) as exc:
            raise SubsystemError(f"{refdes}: {path.name}: {exc}") from exc
        if errors:
            raise SubsystemError(f"{refdes}: {path.name}: {errors[0]}")
        _export(sub, path.parent, library, done, (*stack, path))
        out = path.with_suffix(".json")
        if not out.exists() or out.read_text(encoding="utf-8") != text:
            out.write_text(text, encoding="utf-8")
        done[path] = out
