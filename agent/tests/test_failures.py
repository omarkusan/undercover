import httpx
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from agent import main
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
    assert main.work("CLM-1001", model) == "CLM-1001: decline, payout $0.00."
    assert claim(client)["status"] == "decided"
    assert claim(client)["attempts"] == 1
    assert len(model.received) == 3


def test_a_claim_whose_model_keeps_failing_goes_back_in_the_queue(client):
    model = failing()
    line = main.work("CLM-1001", model)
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
    main.work("CLM-1001", failing())
    line = main.work("CLM-1001", failing())
    assert line.endswith("Left for a handler after 2 attempts.")
    assert claim(client)["status"] == "left_for_handler"
    assert kinds(client) == ["problem", "problem"]


def test_a_claim_agent_that_stops_without_deciding_is_released(client):
    line = main.work("CLM-1001", stub(AIMessage(content="I'm not sure.")))
    assert line == (
        "CLM-1001 failed: The claim agent finished without deciding the claim. "
        "Back in the queue for another try."
    )
    assert kinds(client) == ["message", "problem"]


def test_a_claim_agent_going_round_in_circles_is_stopped(client):
    model = stub(*[call("get_claim", claim_id="CLM-1001") for _ in range(40)])
    main.work("CLM-1001", model)
    assert len(model.received) == main.MAX_MODEL_CALLS
    assert claim(client)["status"] == "waiting"


def test_a_tool_call_that_fails_once_is_tried_again(client, monkeypatch):
    failures = [httpx.ReadTimeout("The backend took too long.")]

    class Flaky(TestClient):
        def get(self, url, **kwargs):
            if url == "/api/claims/CLM-1001" and failures:
                raise failures.pop()
            return super().get(url, **kwargs)

    monkeypatch.setattr(main, "backend", lambda: Flaky(app))
    model = stub(*reads(), decision("decline", 0), AIMessage(content="Declined."))
    assert main.work("CLM-1001", model) == "CLM-1001: decline, payout $0.00."
    assert not failures
    assert kinds(client)[:2] == ["tool_call", "tool_result"]
    assert claim(client)["attempts"] == 1


def test_a_claim_decided_before_a_failure_is_never_decided_again(client):
    model = stub(*reads(), decision("approve", 420.0), *timeouts(4))
    assert main.work("CLM-1001", model) == (
        "CLM-1001: approve, payout $420.00, not paid."
    )
    decided = claim(client)
    assert decided["status"] == "decided"
    assert decided["paid_amount"] is None
    assert "problem" not in kinds(client)

    again = stub(decision("decline", 0), AIMessage(content="Declined."))
    assert main.work("CLM-1001", again) == (
        "CLM-1001: approve, payout $420.00, not paid."
    )
    assert again.received == []
    assert claim(client) == decided


def test_the_line_for_each_way_a_claim_can_end():
    base = {"claim_id": "CLM-1002", "attempts": 1, "paid_amount": None}
    approved = base | {"decision": "approve", "payout": 1150.0}
    assert main.outcome(approved | {"status": "waiting_for_sign_off"}, "") == (
        "CLM-1002: approve, payout $1,150.00, waiting for a handler's sign-off."
    )
    paid = approved | {"status": "decided", "payout": 420.0, "paid_amount": 420.0}
    assert main.outcome(paid, "") == "CLM-1002: approve, payout $420.00, paid."
    referred = base | {"status": "decided", "decision": "refer", "payout": 0.0}
    assert main.outcome(referred, "") == "CLM-1002: refer, payout $0.00."
