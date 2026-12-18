import httpx
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage

from agent import graph, main, tools
from agent.tests.stubs import call, decision, reads, stub
from backend.main import app


def timeouts(count):
    return [TimeoutError("The model took too long.")] * count


def failing():
    """A model whose every call fails, retries included."""
    return stub(*timeouts(4))


def claim(client, claim_id="CLM-1001"):
    return client.get(f"/api/claims/{claim_id}").json()


def kinds(client, claim_id="CLM-1001"):
    steps = client.get(f"/api/claims/{claim_id}/steps").json()
    return [step["kind"] for step in steps]


def test_a_model_error_is_tried_again_within_the_claim(client):
    model = stub(
        *timeouts(1),
        decision("decline", 0),
        AIMessage(content="Declined."),
    )
    assert main.work("CLM-1001", None, model) == "CLM-1001: decline, payout $0.00."
    assert claim(client)["status"] == "decided"
    assert claim(client)["attempts"] == 1
    assert len(model.received) == 3


def test_a_claim_whose_model_keeps_failing_goes_back_in_the_queue(client):
    model = failing()
    line = main.work("CLM-1001", None, model)
    assert len(model.received) == 4
    assert line == (
        "CLM-1001 failed: TimeoutError: The model took too long. "
        "Back in the queue for another try."
    )
    assert claim(client)["status"] == "waiting"
    [problem] = client.get("/api/claims/CLM-1001/steps").json()
    assert problem["kind"] == "problem"
    assert problem["text"].startswith("TimeoutError: The model took too long.")


def test_a_claim_that_fails_twice_is_left_for_a_handler(client):
    main.work("CLM-1001", None, failing())
    line = main.work("CLM-1001", None, failing())
    assert line.endswith("Left for a handler after 2 attempts.")
    assert claim(client)["status"] == "left_for_handler"
    assert kinds(client) == ["problem", "problem"]


def test_a_claim_agent_that_stops_without_deciding_is_released(client):
    line = main.work("CLM-1001", None, stub(AIMessage(content="I'm not sure.")))
    assert line == (
        "CLM-1001 failed: The claim agent finished without deciding the claim. "
        "Back in the queue for another try."
    )
    assert kinds(client) == ["message", "problem"]


def test_a_claim_agent_going_round_in_circles_is_stopped(client):
    model = stub(*[call("get_claim", claim_id="CLM-1001") for _ in range(40)])
    main.work("CLM-1001", None, model)
    assert len(model.received) == graph.MAX_MODEL_CALLS
    assert claim(client)["status"] == "waiting"


def test_a_tool_call_that_fails_once_is_tried_again(client, monkeypatch):
    failures = [httpx.ReadTimeout("The backend took too long.")]

    class Flaky(TestClient):
        def get(self, url, **kwargs):
            if url == "/api/policies/POL-2001" and failures:
                raise failures.pop()
            return super().get(url, **kwargs)

    monkeypatch.setattr(tools, "backend", lambda: Flaky(app))
    model = stub(*reads(), decision("decline", 0), AIMessage(content="Declined."))
    assert main.work("CLM-1001", None, model) == "CLM-1001: decline, payout $0.00."
    assert not failures
    steps = client.get("/api/claims/CLM-1001/steps").json()
    policy_steps = [step for step in steps if step["text"].startswith("get_policy")]
    assert [step["kind"] for step in policy_steps] == ["tool_call", "tool_result"]
    assert claim(client)["attempts"] == 1


def test_a_claim_that_fails_after_its_decision_is_carried_on_not_released(client):
    model = stub(*reads(), decision("approve", 420.0), *timeouts(4))
    assert main.work("CLM-1001", None, model) == (
        "CLM-1001: approve, payout $420.00, not paid yet."
        " The next dispatch carries it on."
    )
    approved = claim(client)
    assert approved["status"] == "in_progress"
    assert approved["paid_amount"] is None
    assert "problem" not in kinds(client)

    again = stub(decision("decline", 0), AIMessage(content="Approved $420.00."))
    assert (
        main.work("CLM-1001", None, again) == "CLM-1001: approve, payout $420.00, paid."
    )
    paid = claim(client)
    assert paid["decision"] == "approve"
    assert paid["paid_amount"] == 420.0
    assert paid["attempts"] == 1
    assert paid["thread_id"] == approved["thread_id"]
    [refusal] = [m for m in again.received[-1] if isinstance(m, ToolMessage)][-1:]
    assert "can't be decided again" in refusal.text


def test_the_line_for_each_way_a_claim_can_end():
    base = {
        "claim_id": "CLM-1002",
        "attempts": 1,
        "paid_amount": None,
        "evaluation_id": None,
    }
    approved = base | {"decision": "approve", "payout": 1150.0}
    assert main.outcome(approved | {"status": "waiting_for_sign_off"}, "") == (
        "CLM-1002: approve, payout $1,150.00, waiting for a handler's sign-off."
    )
    copy = approved | {"status": "waiting_for_sign_off", "evaluation_id": "eval-1"}
    assert main.outcome(copy, "") == (
        "CLM-1002: approve, payout $1,150.00, held for sign-off, which finishes a"
        " copy in an evaluation."
    )
    paid = approved | {"status": "decided", "payout": 420.0, "paid_amount": 420.0}
    assert main.outcome(paid, "") == "CLM-1002: approve, payout $420.00, paid."
    unpaid = approved | {"status": "in_progress", "payout": 420.0}
    assert main.outcome(unpaid, "") == (
        "CLM-1002: approve, payout $420.00, not paid yet."
        " The next dispatch carries it on."
    )
    referred = base | {"status": "decided", "decision": "refer", "payout": 0.0}
    assert main.outcome(referred, "") == "CLM-1002: refer, payout $0.00."
