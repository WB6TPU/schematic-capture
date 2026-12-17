"""User symbol folders: where custom symbols live and how the library is (re)loaded."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths

from ..core.symbols import SymbolLibrary, load_builtin_library

FOLDERS_KEY = "symbolFolders"


def default_symbol_dir() -> Path:
    """Documents/schemcap/symbols: loaded at start-up and where copies are written."""
    docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or str(Path.home())
    return Path(docs) / "schemcap" / "symbols"


def extra_folders(settings: QSettings) -> list[Path]:
    value = settings.value(FOLDERS_KEY, []) or []
    if isinstance(value, str):
        value = [value]
    return [Path(v) for v in value]


def set_extra_folders(settings: QSettings, folders: list[Path]) -> None:
    settings.setValue(FOLDERS_KEY, [str(f) for f in folders])


def symbol_folders(settings: QSettings) -> list[Path]:
    """Folders loaded after the built-in library, in order; later ones win on equal ids."""
    out = [default_symbol_dir(), *extra_folders(settings)]
    return [f for f in dict.fromkeys(out) if f.is_dir()]


def load_library(settings: QSettings) -> SymbolLibrary:
    return load_builtin_library(symbol_folders(settings))
