import pytest
from fastapi.testclient import TestClient

from agent import main
from backend import db
from backend.main import app

SECRETS = (
    "DATABASE_URL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_BASE_URL",
)


@pytest.fixture(autouse=True)
def no_secrets(monkeypatch):
    """Keep the tests off Supabase and Langfuse, even if the shell has their keys."""
    for name in SECRETS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Retry at once, so tests of failures run fast."""
    monkeypatch.setattr(main, "RETRY_DELAY", 0)


@pytest.fixture
def client(tmp_path, monkeypatch):
    """The backend with its own freshly seeded database, which the agent calls."""
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
    db.setup()
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))
    return TestClient(app)
