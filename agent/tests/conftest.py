from concurrent.futures import wait
from typing import Self

import httpx
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import update

from agent import dispatcher, graph, service, tools
from backend import agent_service as service_client
from backend import db
from backend.main import app
from backend.tests.judging import stand_in_judge  # noqa: F401
from backend.tests.sign_in import stand_in_auth  # noqa: F401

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
    monkeypatch.setattr(dispatcher, "RETRY_DELAY", 0)


@pytest.fixture(autouse=True)
def no_backend(monkeypatch):
    """No backend unless a test asks for one, so nothing reaches the one
    `npm run dev` starts."""

    def unreachable(request):
        raise httpx.ConnectError("No backend in this test", request=request)

    monkeypatch.setattr(
        tools,
        "backend",
        lambda: httpx.Client(
            base_url="http://backend", transport=httpx.MockTransport(unreachable)
        ),
    )


@pytest.fixture(autouse=True)
def no_run_going():
    """Each test starts with no dispatch or evaluation running in the service."""
    yield
    wait([run.done for run in service.running])
    service.running.clear()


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
        service_client,
        "client",
        lambda: httpx.Client(
            base_url="http://agent", transport=httpx.MockTransport(pick_up)
        ),
    )
    return claims


class RunningService(TestClient):
    """The agent's service as the backend reaches it: already started, so opening
    a client for a request doesn't start it again. Starting it marks every round
    still running as stopped, which could stop a round the request just resumed."""

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


@pytest.fixture
def agent_service(monkeypatch):
    """The backend tells the agent's own service about each sign-off."""
    monkeypatch.setattr(service_client, "client", lambda: RunningService(service.app))
    return TestClient(service.app)


@pytest.fixture
def client(tmp_path, monkeypatch):
    """The backend with its own freshly seeded database, which the agent calls."""
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
    db.setup()
    monkeypatch.setattr(tools, "backend", lambda: TestClient(app))
    # One event loop for the test's own requests, rather than one for each.
    with TestClient(app) as test_client:
        yield test_client


def recorded_run(client, run_id="dispatch-1"):
    """Record a dispatch, for a claim agent to work a claim in."""
    client.post(
        "/api/dispatches",
        json={
            "run_id": run_id,
            "max_concurrency": 1,
            "model": "openai/gpt-6-luna",
            "reasoning_effort": "low",
            "config_version": 1,
            "claim_ids": [],
        },
    ).raise_for_status()


@pytest.fixture
def queue(client):
    """Leave only the claims given in the queue, as if the rest were decided, so
    a dispatch works just those."""

    def only(*claim_ids):
        with db.engine().begin() as connection:
            connection.execute(
                update(db.claims)
                .where(db.claims.c.claim_id.not_in(claim_ids))
                .values(status="decided")
            )

    return only
