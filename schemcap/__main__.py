"""Start the editor: ``python -m schemcap [file.schx]``."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    from PySide6.QtWidgets import QApplication

    from .core.symbols import load_builtin_library
    from .ui.main_window import MainWindow

    app = QApplication(argv)
    app.setApplicationName("schemcap")
    app.setOrganizationName("schemcap")
    win = MainWindow(load_builtin_library(), argv[1] if len(argv) > 1 else None)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
