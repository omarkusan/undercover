import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from sqlalchemy import select

from agent import graph, main, queue_agent, tools
from agent.tests.stubs import call, decision, stub
from backend import db
from backend.main import app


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


def test_a_run_closes_a_stopped_run_and_carries_on_its_claims_first(
    client, monkeypatch, capsys
):
    client.post("/api/runs", json={"run_id": "stopped-run", "max_claims": 5})
    stopped_partway(client)
    client.post("/api/claims/CLM-1005/start", json={"thread_id": "lost-thread"})
    capsys.readouterr()

    models = [
        stub(decision("decline", 0), AIMessage(content="Declined.")),
        stub(decision("decline", 0, "CLM-1008"), AIMessage(content="Declined.")),
    ]
    monkeypatch.setattr(main, "model", lambda: models.pop(0))
    queue = stub(
        call("work_claim", claim_id="CLM-1008"),
        AIMessage(content="Carried on with CLM-1001 and worked CLM-1008."),
    )
    queue_agent.run_queue(1, queue)

    assert claim(client)["status"] == "decided"
    assert claim(client)["attempts"] == 1
    assert claim(client, "CLM-1008")["status"] == "decided"
    assert claim(client, "CLM-1005")["status"] == "waiting"
    assert step_texts(client, "CLM-1005") == [
        "The run working this claim stopped before the claim was decided."
        " Back in the queue for another try."
    ]
    task = queue.received[0][1].text
    assert task == (
        "Work the waiting claims. This run is capped at 1 claims.\n\n"
        "Before you started, this run carried on with claims that an earlier run"
        " left unfinished. Mention them in your summary:\n"
        "CLM-1001: decline, payout $0.00."
    )
    assert capsys.readouterr().out.splitlines() == [
        "CLM-1001: decline, payout $0.00.",
        "CLM-1008: decline, payout $0.00.",
    ]
    with db.engine().connect() as connection:
        runs = connection.execute(select(db.runs.c.run_id, db.runs.c.status)).all()
    assert [status for _, status in runs] == ["stopped", "finished"]
    assert runs[0].run_id == "stopped-run"


def test_a_run_left_running_is_closed_as_stopped(client):
    client.post("/api/runs", json={"run_id": "stopped-run", "max_claims": 5})
    queue_agent.close_stopped_run()
    stopped = client.get("/api/runs/latest").json()
    assert stopped["run_id"] == "stopped-run"
    assert stopped["status"] == "stopped"
    assert stopped["summary"] == (
        "This run stopped before it finished. The next run carried on with its claims."
    )
    queue_agent.close_stopped_run()
    assert client.get("/api/runs/latest").json() == stopped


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
    assert made["kwargs"] == {
        "autocommit": True,
        "prepare_threshold": 0,
        "row_factory": graph.dict_row,
        "options": "-c search_path=undercover",
    }
