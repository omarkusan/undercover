import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import agent_service
from backend.main import app
from backend.tests.judging import stand_in_judge  # noqa: F401
from backend.tests.sign_in import stand_in_auth  # noqa: F401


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
def agent_calls(monkeypatch):
    """A stand-in for the agent's service, which keeps each claim it's asked to
    pick up and each run it's asked to start, so the tests never reach the one
    `npm run dev` starts."""
    calls = SimpleNamespace(pick_ups=[], starts=[])

    def answer(request):
        if request.url.path.startswith("/claims/"):
            calls.pick_ups.append(request.url.path.split("/")[2])
            return httpx.Response(202)
        calls.starts.append((request.url.path, json.loads(request.content or "null")))
        return httpx.Response(202, json={"run_id": "dispatch-1a2b3c4d"})

    monkeypatch.setattr(agent_service, "client", stand_in(answer))
    return calls


@pytest.fixture
def pick_ups(agent_calls):
    return agent_calls.pick_ups


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A client for the backend, with its own freshly seeded database."""
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
    # One event loop for the whole test, rather than one for each request.
    with TestClient(app) as test_client:
        yield test_client
