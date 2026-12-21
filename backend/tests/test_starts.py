import httpx
import pytest

from backend import agent_service
from backend.tests.conftest import stand_in
from backend.tests.sign_in import as_handler


def start(client, n=7):
    return client.post(
        "/api/dispatches/start", json={"max_concurrency": n}, headers=as_handler()
    )


def test_a_start_reaches_the_service_with_n_and_writes_nothing(client, agent_calls):
    response = start(client)
    assert response.status_code == 202
    assert response.json() == {"run_id": "dispatch-1a2b3c4d"}
    assert agent_calls.starts == [("/dispatches", {"max_concurrency": 7})]
    assert client.get("/api/dispatches/latest").json() is None


def test_the_service_s_refusal_comes_back_with_its_message(client, monkeypatch):
    detail = "dispatch-1a2b3c4d is running. Another dispatch or evaluation can start."
    monkeypatch.setattr(
        agent_service,
        "client",
        stand_in(lambda request: httpx.Response(409, json={"detail": detail})),
    )
    response = start(client)
    assert response.status_code == 409
    assert response.json()["detail"] == detail


def test_a_start_says_so_when_the_service_isn_t_running(client, monkeypatch):
    def unreachable(request):
        raise httpx.ConnectError("Connection refused", request=request)

    monkeypatch.setattr(agent_service, "client", stand_in(unreachable))
    response = start(client)
    assert response.status_code == 503
    assert response.json()["detail"] == (
        "The agent's service isn't running, so the dispatch can't start."
        " Start it with npm run dev."
    )


@pytest.mark.parametrize("n", [0, 26])
def test_a_start_needs_between_1_and_25_claim_agents(client, agent_calls, n):
    assert start(client, n).status_code == 422
    assert agent_calls.starts == []
