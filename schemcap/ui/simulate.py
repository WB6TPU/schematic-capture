"""Simulate command: write the JSON circuit and show it in the rfsim viewer.

The RF system simulator (https://github.com/raya1000/rf-system-simulator,
installed with ``pip install rfsim[viewer]``) is started as a separate
program, ``python -m rfsim.viewer circuit.json``, so schemcap does not import
it and keeps working without it. The viewer watches the JSON file: running
Simulate again rewrites the file and the open viewer re-runs on its own.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

SETTING_PYTHON = "simulator/python"


def simulation_path(doc_path: str | None, temp_dir: str) -> Path:
    """Where Simulate writes the circuit: next to the schematic, so data files
    named relative to it (WAV sources) are found, or in a temp folder."""
    if doc_path:
        return Path(doc_path).with_suffix(".json")
    return Path(temp_dir) / "schemcap_simulate" / "untitled.json"


def simulator_python(settings) -> str:
    """The Python that runs the viewer: the chosen one, else this one."""
    chosen = settings.value(SETTING_PYTHON, "") or ""
    return chosen if chosen and Path(chosen).exists() else sys.executable


def has_viewer(python: str) -> bool:
    """True if ``python`` can import rfsim's viewer."""
    # compare without resolving links: a venv's python links to the base interpreter
    if os.path.normcase(os.path.abspath(python)) == os.path.normcase(os.path.abspath(sys.executable)):
        try:
            return all(importlib.util.find_spec(m) is not None for m in ("rfsim", "pyqtgraph"))
        except (ImportError, ValueError):
            return False
    try:
        run = subprocess.run([python, "-c", "import rfsim.viewer, pyqtgraph"], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return run.returncode == 0


def viewer_command(python: str, json_path: Path) -> list[str]:
    return [python, "-m", "rfsim.viewer", str(Path(json_path).resolve())]


def start_viewer(python: str, json_path: Path) -> subprocess.Popen:
    """Start the viewer as its own process; it outlives this window."""
    kwargs = {}
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(viewer_command(python, json_path), **kwargs)
