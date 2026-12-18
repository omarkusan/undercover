from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from agent import graph, main, queue_agent, service
from agent.tests.stubs import call, decision, reads, stub


def claim(client, claim_id="CLM-1001"):
    return client.get(f"/api/claims/{claim_id}").json()


def held(client):
    """Work CLM-1001 to an approval of $1,250.00, which waits for a sign-off."""
    model = stub(*reads(), decision("approve", 1250.0), AIMessage(content="Held."))
    return main.work("CLM-1001", None, model)


def sign_off(client, handler_id="HND-01"):
    return client.post(
        "/api/claims/CLM-1001/sign-off", json={"handler_id": handler_id}
    ).json()


def no_more_model_calls(monkeypatch):
    """A model the claim agent gets from now on, which must never be called."""
    model = stub()
    monkeypatch.setattr(main, "model", lambda: model)
    return model


def test_a_payout_over_the_limit_waits_for_a_sign_off(client, saved_progress):
    assert held(client) == (
        "CLM-1001: approve, payout $1,250.00, waiting for a handler's sign-off."
    )
    waiting = claim(client)
    assert waiting["status"] == "waiting_for_sign_off"
    assert waiting["paid_amount"] is None
    config: RunnableConfig = {"configurable": {"thread_id": waiting["thread_id"]}}
    state = graph.build(saved_progress).get_state(config)
    assert state.next == ("sign_off",)
    [paused] = state.interrupts
    assert paused.value == {"claim_id": "CLM-1001", "payout": 1250.0}


def test_a_sign_off_resumes_the_claim_and_pays_it_once(
    client, agent_service, monkeypatch, saved_progress
):
    held(client)
    model = no_more_model_calls(monkeypatch)
    signed_off = sign_off(client)
    assert signed_off["status"] == "in_progress"

    paid = claim(client)
    assert paid["status"] == "decided"
    assert paid["paid_amount"] == 1250.0
    assert paid["paid_at"]
    assert paid["signed_off_by"] == "HND-01"
    assert paid["signed_off_at"] == signed_off["signed_off_at"]
    assert paid["thread_id"] == signed_off["thread_id"]
    assert paid["attempts"] == 1
    assert model.received == []
    config: RunnableConfig = {"configurable": {"thread_id": paid["thread_id"]}}
    state = graph.build(saved_progress).get_state(config)
    assert state.values["signed_off_by"] == "HND-01"
    assert state.next == ()

    response = agent_service.post("/claims/CLM-1001/pick-up")
    assert response.status_code == 202
    assert claim(client) == paid


def test_a_sign_off_tells_the_agent_s_service(client, pick_ups):
    held(client)
    sign_off(client)
    assert pick_ups == ["CLM-1001"]


def test_a_claim_signed_off_while_the_agent_was_away_is_paid_by_the_next_run(
    client, monkeypatch
):
    held(client)
    sign_off(client)
    assert claim(client)["paid_amount"] is None
    untouched = stub()
    declines = stub(decision("decline", 0, "CLM-1008"), AIMessage(content="No."))
    models = [untouched, declines]
    monkeypatch.setattr(main, "model", lambda: models.pop(0))
    queue = stub(
        call("work_claim", claim_id="CLM-1008"),
        AIMessage(content="Carried on with CLM-1001 and declined CLM-1008."),
    )
    queue_agent.run_queue(1, queue)
    paid = claim(client)
    assert paid["status"] == "decided"
    assert paid["paid_amount"] == 1250.0
    assert untouched.received == []
    assert claim(client, "CLM-1008")["status"] == "decided"
    assert queue.received[0][1].text.endswith(
        "CLM-1001: approve, payout $1,250.00, paid."
    )


def test_the_agent_s_service_answers(agent_service):
    assert agent_service.get("/health").json() == {"status": "ok"}


def test_the_service_gets_the_checkpointer_ready_when_it_starts(monkeypatch):
    ready = []
    monkeypatch.setattr(graph, "checkpointer", lambda: ready.append("ready"))
    with TestClient(service.app):
        assert ready == []
    monkeypatch.setenv("DATABASE_URL", "postgresql://example")
    with TestClient(service.app):
        assert ready == ["ready"]
