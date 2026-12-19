"""The document store: one schematic, every edit undoable.

Edits are plain functions that mutate a :class:`Schematic`. The store takes a
snapshot before and after each edit, which keeps undo exact and simple. A
schematic of a few hundred parts snapshots in well under a millisecond.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .model import Schematic
from .symbols import SymbolLibrary

Listener = Callable[[], None]


@dataclass
class _Step:
    description: str
    before: Schematic
    after: Schematic


class Document:
    def __init__(self, library: SymbolLibrary, schematic: Schematic | None = None, *, max_undo: int = 500):
        self.library = library
        self.schematic = schematic or Schematic()
        self._undo: list[_Step] = []
        self._redo: list[_Step] = []
        self._listeners: list[Listener] = []
        self._max_undo = max_undo
        self._clean_marker: object | None = None  # identity of the step at last save
        self.path: str | None = None
        self._mark_clean()

    # -- change notification ----------------------------------------------
    def subscribe(self, fn: Listener) -> None:
        self._listeners.append(fn)

    def unsubscribe(self, fn: Listener) -> None:
        if fn in self._listeners:
            self._listeners.remove(fn)

    def _notify(self) -> None:
        for fn in list(self._listeners):
            fn()

    # -- editing ------------------------------------------------------------
    def edit(self, description: str, fn: Callable[[Schematic], object]) -> object:
        """Run ``fn`` on the schematic as one undoable step and return its result.

        If ``fn`` raises, the schematic is restored and nothing is recorded.
        """
        before = self.schematic.copy()
        try:
            result = fn(self.schematic)
        except Exception:
            self.schematic = before
            raise
        if self.schematic.to_dict() == before.to_dict():
            return result  # nothing changed: no undo step
        self._undo.append(_Step(description, before, self.schematic.copy()))
        if len(self._undo) > self._max_undo:
            self._undo.pop(0)
        self._redo.clear()
        self._notify()
        return result

    def replace(self, schematic: Schematic, *, path: str | None = None) -> None:
        """Load a new schematic, clearing history (File > New / Open)."""
        self.schematic = schematic
        self._undo.clear()
        self._redo.clear()
        self.path = path
        self._mark_clean()
        self._notify()

    def remap_symbols(self, mapping: dict[str, str]) -> None:
        """Point components at other symbol ids, in the schematic and its whole history.

        Used after the library is reloaded so that parts already placed keep the
        symbol they were drawn with. Not an undoable step.
        """
        if not mapping:
            return
        sheets = [self.schematic] + [x for st in self._undo + self._redo for x in (st.before, st.after)]
        for sch in sheets:
            for comp in sch.components.values():
                comp.symbol_id = mapping.get(comp.symbol_id, comp.symbol_id)
        self._notify()

    def used_symbol_ids(self) -> set[str]:
        """Symbol ids used by the schematic or anything in its undo history."""
        sheets = [self.schematic] + [x for st in self._undo + self._redo for x in (st.before, st.after)]
        return {c.symbol_id for sch in sheets for c in sch.components.values()}

    # -- undo / redo ----------------------------------------------------------
    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_text(self) -> str:
        return self._undo[-1].description if self._undo else ""

    @property
    def redo_text(self) -> str:
        return self._redo[-1].description if self._redo else ""

    def undo(self) -> None:
        if not self._undo:
            return
        step = self._undo.pop()
        self._redo.append(step)
        self.schematic = step.before.copy()
        self._notify()

    def redo(self) -> None:
        if not self._redo:
            return
        step = self._redo.pop()
        self._undo.append(step)
        self.schematic = step.after.copy()
        self._notify()

    # -- saved state ------------------------------------------------------
    def _top(self) -> object | None:
        return self._undo[-1] if self._undo else None

    def _mark_clean(self) -> None:
        self._clean_marker = self._top()

    def mark_saved(self, path: str | None = None) -> None:
        if path:
            self.path = path
        self._mark_clean()
        self._notify()

    @property
    def dirty(self) -> bool:
        return self._top() is not self._clean_marker
