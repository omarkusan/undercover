import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from sqlalchemy import select

from agent import dispatcher, graph, main, tools
from agent.tests.stubs import call, decides, decision, per_claim, stub
from backend import db
from backend.main import app

CHECKPOINTER = graph.checkpointer  # the real one, before the tests' stand-in


def claim(client, claim_id="CLM-1001"):
    return client.get(f"/api/claims/{claim_id}").json()


def step_texts(client, claim_id="CLM-1001"):
    return [step["text"] for step in client.get(f"/api/claims/{claim_id}/steps").json()]


def stopped_partway(client):
    """Work CLM-1001 until a stop, as Ctrl-C would, after the claim and policy."""
    model = stub(
        call("get_claim", claim_id="CLM-1001"),
        call("get_policy", policy_id="POL-2001"),
        KeyboardInterrupt(),
    )
    with pytest.raises(KeyboardInterrupt):
        main.work("CLM-1001", None, model)


def test_a_claim_stopped_partway_carries_on_from_its_last_step(client):
    stopped_partway(client)
    stopped = claim(client)
    assert stopped["status"] == "in_progress"
    assert stopped["attempts"] == 1
    before = step_texts(client)

    model = stub(decision("decline", 0), AIMessage(content="Declined."))
    assert main.work("CLM-1001", None, model) == "CLM-1001: decline, payout $0.00."
    first_call = model.received[0]
    assert [m.name for m in first_call if isinstance(m, ToolMessage)] == [
        "get_claim",
        "get_policy",
    ]
    decided = claim(client)
    assert decided["status"] == "decided"
    assert decided["thread_id"] == stopped["thread_id"]
    assert decided["attempts"] == 1
    after = step_texts(client)
    assert after[: len(before)] == before
    assert sum(text.startswith("get_claim {") for text in after) == 1
    assert sum(text.startswith("decide_claim {") for text in after) == 1


def test_a_claim_stopped_between_its_decision_and_payment_is_paid_once(
    client, monkeypatch
):
    stops = [KeyboardInterrupt()]

    class StopsAtPayment(TestClient):
        def post(self, url, **kwargs):
            if url.endswith("/payment") and stops:
                raise stops.pop()
            return super().post(url, **kwargs)

    monkeypatch.setattr(tools, "backend", lambda: StopsAtPayment(app))
    model = stub(decision("approve", 420.0), AIMessage(content="Approved."))
    with pytest.raises(KeyboardInterrupt):
        main.work("CLM-1001", None, model)
    approved = claim(client)
    assert approved["status"] == "in_progress"
    assert approved["paid_amount"] is None

    untouched = stub()
    assert main.work("CLM-1001", None, untouched) == (
        "CLM-1001: approve, payout $420.00, paid."
    )
    assert untouched.received == []
    paid = claim(client)
    assert paid["status"] == "decided"
    assert paid["paid_amount"] == 420.0
    assert paid["attempts"] == 1
    assert main.work("CLM-1001", None, stub()).endswith("paid.")
    assert claim(client)["paid_at"] == paid["paid_at"]


def test_a_claim_that_fails_with_an_error_starts_afresh(client):
    failing = stub(
        call("get_claim", claim_id="CLM-1001"),
        *[TimeoutError("The model took too long.")] * 4,
    )
    assert main.work("CLM-1001", None, failing).endswith(
        "Back in the queue for another try."
    )
    first = claim(client)
    assert first["status"] == "waiting"

    model = stub(decision("decline", 0), AIMessage(content="Declined."))
    main.work("CLM-1001", None, model)
    second = claim(client)
    assert second["status"] == "decided"
    assert second["attempts"] == 2
    assert second["thread_id"] != first["thread_id"]
    assert not [m for m in model.received[0] if isinstance(m, ToolMessage)]


def test_a_claim_stopped_partway_in_one_dispatch_is_carried_on_by_the_next(
    client, queue, monkeypatch
):
    queue("CLM-1001", "CLM-1008")
    client.post(
        "/api/dispatches",
        json={
            "run_id": "dispatch-1",
            "max_concurrency": 3,
            "model": "openai/gpt-6-luna",
            "reasoning_effort": "low",
            "config_version": 1,
            "claim_ids": ["CLM-1001", "CLM-1008"],
        },
    )
    model = stub(
        call("get_claim", claim_id="CLM-1001"),
        call("get_policy", policy_id="POL-2001"),
        KeyboardInterrupt(),
    )
    with pytest.raises(KeyboardInterrupt):
        main.work("CLM-1001", "dispatch-1", model)
    stopped = claim(client)
    client.post("/api/runs/stop-running")

    model = per_claim(CLM_1001=decides("CLM-1001"), CLM_1008=decides("CLM-1008"))
    monkeypatch.setattr(main, "model", lambda _config: model)
    dispatcher.dispatch("dispatch-2", 3)

    carried_on = claim(client)
    assert carried_on["status"] == "decided"
    assert carried_on["thread_id"] == stopped["thread_id"]
    assert carried_on["attempts"] == 1
    assert claim(client, "CLM-1008")["status"] == "decided"
    assert sum(text.startswith("get_claim {") for text in step_texts(client)) == 1
    runs = client.get("/api/dispatches/latest").json()
    assert (runs["run_id"], runs["status"]) == ("dispatch-2", "finished")
    with db.engine().connect() as connection:
        calls = connection.execute(
            select(db.model_calls.c.run_id).where(
                db.model_calls.c.claim_id == "CLM-1001"
            )
        ).scalars()
        assert list(calls) == ["dispatch-1", "dispatch-1", "dispatch-2", "dispatch-2"]


def test_the_pool_checks_each_connection_before_handing_it_out(monkeypatch):
    still_working = graph.Pool.check_connection
    made = {}

    class StandIn:
        check_connection = still_working

        def __init__(self, url: str, **options: object) -> None:
            made.update(options)

    monkeypatch.setattr(graph, "Pool", StandIn)
    graph.pool.__wrapped__("postgresql://example")
    assert made["check"] is still_working
    assert made["max_size"] == 4
    assert made["timeout"] == 120
    assert made["kwargs"] == {
        "autocommit": True,
        "prepare_threshold": 0,
        "row_factory": graph.dict_row,
        "options": "-c search_path=undercover",
    }


def test_each_claim_run_gets_a_saver_of_its_own_on_the_shared_pool(monkeypatch):
    shared_pool = object()
    savers = []

    class StandIn:
        def __init__(self, pool):
            assert pool is shared_pool
            savers.append(self)

        def setup(self):
            savers.append("set up")

    monkeypatch.setenv("DATABASE_URL", "postgresql://example")
    monkeypatch.setattr(graph, "pool", lambda url: shared_pool)
    monkeypatch.setattr(graph, "PostgresSaver", StandIn)
    graph.set_up.cache_clear()
    first, second = CHECKPOINTER(), CHECKPOINTER()
    graph.set_up.cache_clear()
    assert first is not second
    assert savers.count("set up") == 1
