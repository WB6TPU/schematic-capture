import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from schemcap.core.symbols import load_builtin_library  # noqa: E402


@pytest.fixture(scope="session")
def lib():
    library = load_builtin_library()
    assert not library.errors, library.errors
    return library
