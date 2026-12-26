"""Simulate command: write the JSON circuit and show it in the rfsim viewer.

The RF system simulator (https://github.com/raya1000/rf-system-simulator,
installed with ``pip install rfsim[viewer]``) is started as a separate
program, ``python -m rfsim.viewer circuit.json``, so schemcap does not import
it and keeps working without it. Its one-file build, rfsim_app.py, works too:
next to schemcap_app.py it is found by itself. The viewer watches the JSON file: running
Simulate again rewrites the file and the open viewer re-runs on its own.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

SETTING_PYTHON = "simulator/python"  # a Python with rfsim installed, or the path of rfsim_app.py
SINGLE_FILE = "rfsim_app.py"
SINGLE_FILE_MARK = "RFSIM_SINGLE_FILE = "  # in the first lines of every one-file build that has "check"


def simulation_path(doc_path: str | None, temp_dir: str) -> Path:
    """Where Simulate writes the circuit: next to the schematic, so data files
    named relative to it (WAV sources) are found, or in a temp folder."""
    if doc_path:
        return Path(doc_path).with_suffix(".json")
    return Path(temp_dir) / "schemcap_simulate" / "untitled.json"


def app_folder() -> Path | None:
    """The folder of the program that was started, such as schemcap_app.py."""
    main = getattr(sys.modules.get("__main__"), "__file__", None)
    return Path(main).absolute().parent if main else None


def simulator_python(settings) -> str:
    """What runs the viewer: the chosen Python or rfsim_app.py, else this
    Python if it has rfsim, else an rfsim_app.py next to this program."""
    chosen = settings.value(SETTING_PYTHON, "") or ""
    if chosen and Path(chosen).exists():
        return chosen
    folder = app_folder()
    if folder and (folder / SINGLE_FILE).is_file() and not has_viewer(sys.executable):
        return str(folder / SINGLE_FILE)
    return sys.executable


def is_single_file(simulator: str) -> bool:
    return simulator.lower().endswith(".py")


def single_file_problem(path: str) -> str:
    """Why the one-file simulator at ``path`` cannot run here; empty if it can."""
    try:
        with open(path, encoding="utf-8") as f:
            head = f.read(8000)
    except (OSError, UnicodeDecodeError) as exc:
        return f"Could not read {path}: {exc}"
    if SINGLE_FILE_MARK not in head:  # do not run some other script
        return f"{path} is not the RF simulator, or is an older copy of it. Get the current {SINGLE_FILE}."
    try:
        run = subprocess.run([sys.executable, path, "check"], capture_output=True, text=True, timeout=60,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"Could not run {path}: {exc}"
    return "" if run.returncode == 0 else run.stderr.strip() or f"{path} does not run in {sys.executable}."


def has_viewer(python: str) -> bool:
    """True if ``python`` can import rfsim's viewer, or is a working rfsim_app.py."""
    if is_single_file(python):
        return not single_file_problem(python)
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
    start = [sys.executable, python, "view"] if is_single_file(python) else [python, "-m", "rfsim.viewer"]
    return [*start, str(Path(json_path).resolve())]


def start_viewer(python: str, json_path: Path) -> subprocess.Popen:
    """Start the viewer as its own process; it outlives this window."""
    kwargs = {}
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(viewer_command(python, json_path), **kwargs)
