import httpx
import pytest
from sqlalchemy import select, update

from backend import agent_service, db
from backend.tests.conftest import stand_in

AGENT_SERVICE = agent_service.client  # the real one, before the tests' stand-in


def start(client, claim_id="CLM-1001", thread_id="thread-1"):
    return client.post(f"/api/claims/{claim_id}/start", json={"thread_id": thread_id})


def decide(client, decision="approve", payout=420.0, claim_id="CLM-1001"):
    return client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reasons": "The delay was covered.",
            "policy_section": "Section 3, Trip Delay",
        },
    )


def pay(client, amount, claim_id="CLM-1001"):
    return client.post(f"/api/claims/{claim_id}/payment", json={"amount": amount})


def sign_off(client, handler_id="HND-01", claim_id="CLM-1001"):
    return client.post(
        f"/api/claims/{claim_id}/sign-off", json={"handler_id": handler_id}
    )


def test_start_moves_a_waiting_claim_into_progress(client):
    claim = start(client).json()
    assert claim["status"] == "in_progress"
    assert claim["thread_id"] == "thread-1"


def test_a_claim_in_progress_can_be_started_again(client):
    start(client)
    assert start(client, thread_id="thread-2").json()["thread_id"] == "thread-2"


def test_a_decided_claim_cannot_be_started(client):
    start(client)
    decide(client, decision="decline", payout=0)
    response = start(client, thread_id="thread-2")
    assert response.status_code == 409
    assert response.json()["detail"] == "CLM-1001 is decided, so it can't be started"


def test_an_approval_waiting_to_be_paid_cannot_be_started(client):
    start(client)
    approved = decide(client).json()
    for thread_id in ("thread-1", "thread-2"):
        response = start(client, thread_id=thread_id)
        assert response.status_code == 409
        assert response.json()["detail"] == (
            "CLM-1001 already has a decision, so it can't be started"
        )
    assert client.get("/api/claims/CLM-1001").json() == approved


def test_starting_again_under_the_same_thread_is_the_same_attempt(client):
    start(client)
    claim = start(client).json()
    assert claim["status"] == "in_progress"
    assert claim["thread_id"] == "thread-1"
    assert claim["attempts"] == 1


def test_steps_come_back_in_order(client):
    for kind, text in [("tool_call", "get_claim"), ("tool_result", "the claim")]:
        response = client.post(
            "/api/claims/CLM-1001/steps",
            json={"thread_id": "thread-1", "kind": kind, "text": text},
        )
        assert response.status_code == 200
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [(step["kind"], step["text"]) for step in steps] == [
        ("tool_call", "get_claim"),
        ("tool_result", "the claim"),
    ]
    assert steps[0]["thread_id"] == "thread-1"
    assert steps[0]["created_at"]
    assert client.get("/api/claims/CLM-1002/steps").json() == []


def test_a_step_needs_a_known_kind(client):
    response = client.post(
        "/api/claims/CLM-1001/steps",
        json={"thread_id": "thread-1", "kind": "guess", "text": "hmm"},
    )
    assert response.status_code == 422


def test_an_approval_within_the_limit_stays_in_progress_until_it_is_paid(client):
    start(client)
    claim = decide(client).json()
    assert claim["status"] == "in_progress"
    assert claim["decision"] == "approve"
    assert claim["payout"] == 420.0
    assert claim["reasons"] == "The delay was covered."
    assert claim["policy_section"] == "Section 3, Trip Delay"
    assert claim["decided_at"]
    assert claim["paid_amount"] is None
    paid = pay(client, 420).json()
    assert paid["status"] == "decided"
    assert paid["paid_amount"] == 420.0


@pytest.mark.parametrize(
    ("payout", "status"),
    [(1000.0, "in_progress"), (1000.01, "waiting_for_sign_off")],
)
def test_the_approval_limit(client, payout, status):
    start(client)
    assert decide(client, payout=payout).json()["status"] == status


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_declines_and_referrals_are_decided_with_no_payout(client, decision):
    start(client)
    claim = decide(client, decision=decision, payout=0).json()
    assert claim["status"] == "decided"
    assert claim["payout"] == 0


def test_invalid_decisions_are_refused(client):
    start(client)
    assert decide(client, decision="maybe").status_code == 422
    assert decide(client, decision="decline", payout=50).status_code == 422
    assert decide(client, payout=-1).status_code == 422


def test_a_repeat_of_the_decision_returns_the_claim_unchanged(client):
    start(client)
    approved = decide(client).json()
    again = decide(client)
    assert again.status_code == 200
    assert again.json() == approved
    start(client, claim_id="CLM-1002")
    held = decide(client, payout=1250, claim_id="CLM-1002").json()
    assert decide(client, payout=1250, claim_id="CLM-1002").json() == held


@pytest.mark.parametrize(
    ("decision", "payout"), [("decline", 0), ("refer", 0), ("approve", 400.0)]
)
def test_a_different_decision_on_a_decided_claim_is_refused(client, decision, payout):
    start(client)
    approved = decide(client).json()
    response = decide(client, decision=decision, payout=payout)
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "CLM-1001 has already been decided (approve, payout $420.00),"
        " so it can't be decided again"
    )
    assert client.get("/api/claims/CLM-1001").json() == approved


def test_only_a_claim_in_progress_can_be_decided(client):
    response = decide(client)
    assert response.status_code == 409
    assert response.json()["detail"] == "CLM-1001 is waiting, so it can't be decided"


def test_paying_an_approved_claim(client):
    start(client)
    decide(client)
    claim = pay(client, 420).json()
    assert claim["paid_amount"] == 420.0
    assert claim["paid_at"]


def test_a_payment_must_be_the_approved_payout(client):
    start(client)
    decide(client)
    response = pay(client, 400)
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "The payment must be the approved payout of $420.00"
    )


def test_a_repeat_payment_returns_the_claim_paid_once(client):
    start(client)
    decide(client)
    paid = pay(client, 420).json()
    again = pay(client, 420)
    assert again.status_code == 200
    assert again.json() == paid
    assert again.json()["paid_amount"] == 420.0


def test_a_claim_is_never_paid_a_different_amount_after_its_payment(client):
    start(client)
    decide(client)
    pay(client, 420)
    response = pay(client, 400)
    assert response.status_code == 409
    assert response.json()["detail"] == "CLM-1001 has already been paid $420.00"


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_only_approved_claims_are_paid(client, decision):
    start(client)
    decide(client, decision=decision, payout=0)
    response = pay(client, 420)
    assert response.status_code == 409
    assert response.json()["detail"] == "CLM-1001 isn't approved, so it can't be paid"


def test_a_payment_over_the_limit_waits_for_sign_off(client):
    start(client)
    decide(client, payout=1250)
    response = pay(client, 1250)
    assert response.status_code == 409
    assert "needs a handler's sign-off" in response.json()["detail"]
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "waiting_for_sign_off"
    assert claim["paid_amount"] is None


def test_a_sign_off_records_who_and_when_and_pays_nothing(client, pick_ups):
    start(client)
    decide(client, payout=1250)
    claim = sign_off(client).json()
    assert claim["status"] == "in_progress"
    assert claim["signed_off_by"] == "HND-01"
    assert claim["signed_off_at"]
    assert claim["paid_amount"] is None
    assert pick_ups == ["CLM-1001"]


def test_a_payment_over_the_limit_is_made_only_after_the_sign_off(client):
    start(client)
    decide(client, payout=1250)
    assert pay(client, 1250).status_code == 409
    signed_off = sign_off(client).json()
    paid = pay(client, 1250).json()
    assert paid["status"] == "decided"
    assert paid["paid_amount"] == 1250.0
    assert paid["signed_off_by"] == signed_off["signed_off_by"]
    assert pay(client, 1250).json() == paid


def test_the_agent_is_told_only_once_the_sign_off_is_saved(client, monkeypatch):
    seen = []

    def read_the_claim(request):
        with db.engine().connect() as connection:
            seen.append(
                connection.execute(
                    select(db.claims.c.status, db.claims.c.signed_off_by).where(
                        db.claims.c.claim_id == "CLM-1001"
                    )
                ).one()
            )
        return httpx.Response(202)

    monkeypatch.setattr(agent_service, "client", stand_in(read_the_claim))
    start(client)
    decide(client, payout=1250)
    sign_off(client)
    assert seen == [("in_progress", "HND-01")]


def test_the_sign_off_stands_when_the_agent_cannot_be_reached(client, monkeypatch):
    def unreachable(request):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(agent_service, "client", stand_in(unreachable))
    start(client)
    decide(client, payout=1250)
    response = sign_off(client)
    assert response.status_code == 200
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "in_progress"
    assert claim["signed_off_by"] == "HND-01"


def test_the_agent_is_at_undercover_agent(monkeypatch):
    monkeypatch.delenv("UNDERCOVER_AGENT", raising=False)
    assert str(AGENT_SERVICE().base_url) == "http://127.0.0.1:8002"
    monkeypatch.setenv("UNDERCOVER_AGENT", "http://agent.example.com")
    assert str(AGENT_SERVICE().base_url) == "http://agent.example.com"


def test_only_a_claim_waiting_for_sign_off_can_be_signed_off(client):
    start(client)
    decide(client)
    response = sign_off(client)
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "CLM-1001 is in progress, so there is nothing to sign off"
    )


def test_an_unknown_handler_cannot_sign_off(client):
    start(client)
    decide(client, payout=1250)
    assert sign_off(client, handler_id="HND-99").status_code == 404


def test_a_handler_without_authority_cannot_sign_off(client):
    record = next(h for h in db.read("handlers.json") if h["handler_id"] == "HND-03")
    with db.engine().begin() as connection:
        connection.execute(
            update(db.handlers)
            .where(db.handlers.c.handler_id == "HND-03")
            .values(record=record | {"can_approve_over_limit": False})
        )
    start(client)
    decide(client, payout=1250)
    response = sign_off(client, handler_id="HND-03")
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Priya Raman can't sign off payouts over $1,000.00"
    )


def test_the_queue_shows_the_decision(client):
    start(client)
    decide(client, payout=1250)
    first = client.get("/api/claims").json()[0]
    assert first["status"] == "waiting_for_sign_off"
    assert first["decision"] == "approve"
    assert first["payout"] == 1250.0


def release(client, claim_id="CLM-1001", problem="TimeoutError: too slow"):
    return client.post(
        f"/api/claims/{claim_id}/release",
        json={"thread_id": "thread-1", "problem": problem},
    )


def test_start_counts_the_attempts(client):
    assert client.get("/api/claims/CLM-1001").json()["attempts"] == 0
    start(client)
    assert start(client, thread_id="thread-2").json()["attempts"] == 2


def test_a_claim_released_after_one_attempt_goes_back_in_the_queue(client):
    start(client)
    claim = release(client).json()
    assert claim["status"] == "waiting"
    [step] = client.get("/api/claims/CLM-1001/steps").json()
    assert step["kind"] == "problem"
    assert step["thread_id"] == "thread-1"
    assert step["text"] == "TimeoutError: too slow. Back in the queue for another try."


def test_a_claim_released_after_two_attempts_is_left_for_a_handler(client):
    start(client)
    release(client)
    start(client)
    claim = release(client, problem="The claim agent stopped.").json()
    assert claim["status"] == "left_for_handler"
    assert claim["attempts"] == 2
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [step["kind"] for step in steps] == ["problem", "problem"]
    assert steps[1]["text"] == (
        "The claim agent stopped. Left for a handler after 2 attempts."
    )


def test_only_a_claim_in_progress_can_be_released(client):
    response = release(client)
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "CLM-1001 is waiting, so there is nothing to release"
    )
    start(client)
    decided = decide(client).json()
    response = release(client)
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "CLM-1001 already has a decision, so it can't be released"
    )
    assert client.get("/api/claims/CLM-1001").json() == decided
    assert client.get("/api/claims/CLM-1001/steps").json() == []


def test_a_claim_left_for_a_handler_can_be_run_again_by_its_id(client):
    for _ in range(2):
        start(client)
        release(client)
    claim = start(client, thread_id="thread-3").json()
    assert claim["status"] == "in_progress"
    assert claim["attempts"] == 3
    assert release(client).json()["status"] == "left_for_handler"


def test_an_agent_cannot_add_a_problem_step(client):
    response = client.post(
        "/api/claims/CLM-1001/steps",
        json={"thread_id": "thread-1", "kind": "problem", "text": "Made up."},
    )
    assert response.status_code == 422
