import pytest
from fastapi.testclient import TestClient

from backend import db
from backend.main import app


@pytest.fixture(autouse=True)
def no_database_url(monkeypatch):
    """Keep the tests on SQLite, even if the shell has DATABASE_URL."""
    monkeypatch.delenv("DATABASE_URL", raising=False)


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A client for the backend, with its own freshly seeded database."""
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
    db.setup()
    return TestClient(app)
