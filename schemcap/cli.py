"""Command-line netlister, for scripts and the solver pipeline.

    schemcap-netlist circuit.schx                 # SPICE to stdout
    schemcap-netlist circuit.schx -f json -o out.json
    schemcap-netlist circuit.schx --check         # exit 1 on errors
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .core import fileio
from .core.netlist import build_circuit, check
from .core.symbols import load_builtin_library
from .core.writers import get_writer, writers


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="schemcap-netlist", description=__doc__.splitlines()[0])
    ap.add_argument("schematic", type=Path)
    ap.add_argument("-f", "--format", default="spice", choices=[w.id for w in writers()])
    ap.add_argument("-o", "--output", type=Path, help="output file (default: stdout)")
    ap.add_argument("--check", action="store_true", help="run electrical checks; exit 1 if any error")
    ap.add_argument("--library", type=Path, action="append", default=[], help="extra symbol folder")
    args = ap.parse_args(argv)

    lib = load_builtin_library(args.library)
    try:
        sch, warnings = fileio.load(args.schematic, lib)
    except (OSError, fileio.FileFormatError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    issues = check(sch, lib)
    for issue in issues:
        print(str(issue), file=sys.stderr)
    if args.check:
        return 1 if any(i.severity == "error" for i in issues) else 0
    text = get_writer(args.format).write(build_circuit(sch, lib))
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
