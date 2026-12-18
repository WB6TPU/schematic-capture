"""The single-file build runs on its own and matches the package."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build_single_file  # noqa: E402


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    return build_single_file.build(tmp_path_factory.mktemp("dist") / "schemcap_app.py")


def py(*args, cwd):
    return subprocess.run([sys.executable, "-I", *args], cwd=cwd, capture_output=True, text=True, timeout=120)


def test_netlist_matches_package(bundle, tmp_path):
    example = str(ROOT / "examples" / "rc_lowpass.schx")
    single = py(str(bundle), "netlist", example, cwd=tmp_path)
    package = py("-m", "schemcap.cli", example, cwd=ROOT)
    assert single.returncode == 0, single.stderr
    assert single.stdout == package.stdout


def test_editor_loads_from_the_bundle(bundle, tmp_path):
    code = (
        "import os, runpy\n"
        "os.environ['QT_QPA_PLATFORM'] = 'offscreen'\n"
        f"runpy.run_path({str(bundle)!r})\n"
        "from PySide6.QtWidgets import QApplication\n"
        "app = QApplication([])\n"
        "from schemcap.core.symbols import load_builtin_library\n"
        "from schemcap.ui.main_window import MainWindow\n"
        "import schemcap.ui.main_window as m\n"
        "lib = load_builtin_library()\n"
        "assert not lib.errors, lib.errors\n"
        "MainWindow(lib, offer_recovery=False)\n"
        "print(len(lib), m.__file__)\n"
    )
    out = py("-c", code, cwd=tmp_path)
    assert out.returncode == 0, out.stderr
    count, origin = out.stdout.split()
    assert int(count) == len(list((ROOT / "schemcap" / "library").glob("*.json")))
    assert origin.startswith(str(bundle))


def test_editor_without_pyside6_explains(bundle, tmp_path):
    code = (
        "import runpy, sys\n"
        "sys.modules['PySide6'] = None\n"
        f"ns = runpy.run_path({str(bundle)!r}, run_name='bundle')\n"
        "sys.exit(ns['main'](['schemcap_app.py']))\n"
    )
    out = py("-c", code, cwd=tmp_path)
    assert out.returncode == 1
    assert "pip install PySide6" in out.stderr
    assert "Traceback" not in out.stderr
