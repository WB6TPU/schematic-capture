"""Reference ("golden") circuits built through the editing API."""

from schemcap.core import edits
from schemcap.core.model import Schematic


def rc_lowpass(lib) -> Schematic:
    """V1 -> R1 -> OUT, C1 from OUT to ground.

    Layout (grid 10):  V1 at (0,0) pins (0,-40)/(0,40); R1 rotated 90 at (60,-40)
    pins (90,-40)/(30,-40); C1 at (120,0) pins (120,-30)/(120,30).
    """
    sch = Schematic(title="RC low-pass")
    v1 = edits.place_component(sch, lib, "vsin", 0, 0)
    v1.props.update({"amplitude": "1", "freq": "1k", "ac": "1"})
    r1 = edits.place_component(sch, lib, "resistor", 60, -40, rotation=90)
    r1.props["value"] = "1k"
    c1 = edits.place_component(sch, lib, "capacitor", 120, 0)
    c1.props["value"] = "100n"
    edits.place_component(sch, lib, "ground", 0, 60)
    edits.place_component(sch, lib, "ground", 120, 60)
    lbl = edits.place_component(sch, lib, "netlabel", 120, -40)
    lbl.props["net"] = "OUT"
    lbl_in = edits.place_component(sch, lib, "netlabel", 0, -60)
    lbl_in.props["net"] = "IN"
    # wires
    edits.add_wire_path(sch, [(0, -40), (30, -40)], lib)           # V1+ to R1 pin 2
    edits.add_wire_path(sch, [(0, -40), (0, -60)], lib)            # IN label
    edits.add_wire_path(sch, [(90, -40), (120, -40), (120, -30)], lib)  # R1 to C1
    edits.add_wire_path(sch, [(0, 40), (0, 60)], lib)
    edits.add_wire_path(sch, [(120, 30), (120, 60)], lib)
    sch.directives = ".ac dec 20 10 1Meg"
    return sch


def divider(lib) -> Schematic:
    """V1 5 V across R1 + R2 in series, midpoint labelled MID."""
    sch = Schematic(title="Divider")
    edits.place_component(sch, lib, "vdc", 0, 0)
    r1 = edits.place_component(sch, lib, "resistor", 60, -10)
    r1.props["value"] = "10k"
    r2 = edits.place_component(sch, lib, "resistor", 60, 50)
    r2.props["value"] = "10k"
    edits.place_component(sch, lib, "ground", 0, 90)
    edits.add_wire_path(sch, [(0, -40), (60, -40)], lib)   # V+ to R1 top
    edits.add_wire_path(sch, [(60, 20), (60, 20)], lib)    # degenerate: ignored
    edits.add_wire_path(sch, [(0, 40), (0, 90)], lib)
    edits.add_wire_path(sch, [(60, 80), (60, 90), (0, 90)], lib)
    mid = edits.place_component(sch, lib, "netlabel", 60, 20)  # R1 bottom touches R2 top at (60,20)
    mid.props["net"] = "MID"
    return sch
