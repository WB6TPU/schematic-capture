"""Component labels (refdes, value) must never overlap the symbol drawing."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QPainterPath, QPainterPathStroker  # noqa: E402

from schemcap.core import edits  # noqa: E402
from schemcap.core.model import Schematic  # noqa: E402
from schemcap.ui.items import ComponentItem  # noqa: E402
from schemcap.ui.render import graphics_path, orientation_transform  # noqa: E402

ORIENTATIONS = [(r, m) for m in (False, True) for r in (0, 90, 180, 270)]


def overlaps(lib):
    found = []
    for sym in lib:
        if not sym.is_element:
            continue
        for rot, mir in ORIENTATIONS:
            comp = edits.place_component(Schematic(), lib, sym.id, 0, 0, rot, mir)
            item = ComponentItem(comp, sym)
            stroker = QPainterPathStroker()
            stroker.setWidth(2)
            body = orientation_transform(rot, mir).map(graphics_path(sym))
            solid = QPainterPath(stroker.createStroke(body))
            for line in item.label_rects():
                if solid.intersects(line):
                    found.append(f"{sym.id} rot={rot} mirror={mir}")
                    break
    return found


def test_labels_clear_of_symbol_in_every_orientation(qapp, lib):
    assert overlaps(lib) == []
