import pytest

from build_db import build


@pytest.fixture(scope="session")
def store():
    """One freshly built store, shared by all tests."""
    db = build()
    yield db
    db.close()
