import httpx
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from agent import graph, service, tools
from backend import db
from backend import main as backend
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
    monkeypatch.setattr(graph, "RETRY_DELAY", 0)


@pytest.fixture(autouse=True)
def saved_progress(monkeypatch):
    """One in-memory checkpointer, shared by every claim graph the test builds,
    as each run of the agent finds the same checkpoints in Supabase."""
    saver = InMemorySaver()
    monkeypatch.setattr(graph, "checkpointer", lambda: saver)
    return saver


@pytest.fixture(autouse=True)
def pick_ups(monkeypatch):
    """A stand-in for the agent's service, which keeps the claims the backend tells
    it about, so the tests never reach the one `npm run dev` starts."""
    claims = []

    def pick_up(request):
        claims.append(request.url.path.split("/")[2])
        return httpx.Response(202)

    monkeypatch.setattr(
        backend,
        "agent_service",
        lambda: httpx.Client(
            base_url="http://agent", transport=httpx.MockTransport(pick_up)
        ),
    )
    return claims


@pytest.fixture
def agent_service(monkeypatch):
    """The backend tells the agent's own service about each sign-off."""
    monkeypatch.setattr(backend, "agent_service", lambda: TestClient(service.app))
    return TestClient(service.app)


@pytest.fixture
def client(tmp_path, monkeypatch):
    """The backend with its own freshly seeded database, which the agent calls."""
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
    db.setup()
    monkeypatch.setattr(tools, "backend", lambda: TestClient(app))
    return TestClient(app)
