"""Changes made to the open schematic's file by another program.

The RF simulator's window can edit part values and save them to the ``.schx``.
Comparing the file with the text schemcap last read or wrote shows what the
other program did, whatever has been edited here since.
"""

from __future__ import annotations

import json

PropChanges = dict[str, dict[str, str]]  # component id -> property -> new value


def value_changes(before: str, after: str) -> PropChanges | None:
    """Property values that differ between two versions of a file.

    Returns None when anything else differs too (parts, wires, positions), so
    the change cannot be taken over value by value."""
    a, b = json.loads(before), json.loads(after)
    if not isinstance(a, dict) or not isinstance(b, dict):
        return None
    old = {c["id"]: c for c in a.get("components", [])}
    new = {c["id"]: c for c in b.get("components", [])}
    if old.keys() != new.keys():
        return None
    changes: PropChanges = {}
    for cid, c in new.items():
        was, now = old[cid].get("props", {}), c.get("props", {})
        if {**old[cid], "props": {}} != {**c, "props": {}} or was.keys() - now.keys():
            return None
        diff = {k: str(v) for k, v in now.items() if was.get(k) != v}
        if diff:
            changes[cid] = diff
    if {**a, "components": []} != {**b, "components": []}:
        return None
    return changes
