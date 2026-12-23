import sqlite3

import pytest

from build_db import build


@pytest.fixture(scope="session")
def store():
    """One freshly built store, shared by all tests."""
    db = build()
    yield db
    db.close()


@pytest.fixture(scope="session")
def db_path(store, tmp_path_factory):
    """The same store saved as a file in a temporary folder, so tests never touch the real one."""
    path = tmp_path_factory.mktemp("store") / "store.db"
    file = sqlite3.connect(path)
    store.backup(file)
    file.close()
    return path
