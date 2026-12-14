import httpx
import pytest
from fastapi.testclient import TestClient

from backend import db, main
from backend.main import app


@pytest.fixture(autouse=True)
def no_database_url(monkeypatch):
    """Keep the tests on SQLite, even if the shell has DATABASE_URL."""
    monkeypatch.delenv("DATABASE_URL", raising=False)


def stand_in(answer):
    """A client for a stand-in for the agent's service, which answers with answer."""
    return lambda: httpx.Client(
        base_url="http://agent", transport=httpx.MockTransport(answer)
    )


@pytest.fixture(autouse=True)
def pick_ups(monkeypatch):
    """A stand-in for the agent's service, which keeps the claims it's told about,
    so the tests never reach the one `npm run dev` starts."""
    claims = []

    def pick_up(request):
        claims.append(request.url.path.split("/")[2])
        return httpx.Response(202)

    monkeypatch.setattr(main, "agent_service", stand_in(pick_up))
    return claims


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A client for the backend, with its own freshly seeded database."""
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
    db.setup()
    return TestClient(app)
