import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from backend import db
from backend.tests.sign_in import as_handler

EVALS = Path(__file__).resolve().parents[2] / "data" / "evals"
DECISION_FIELDS = (
    "handler_id",
    "decided_on",
    "reason",
    "reference",
    "calculation",
    "tests",
    "difficulty",
    "failure_class",
    "needs",
    "tone",
    "tiny",
    "over_approval_limit",
)


def create(client, claim_set="evaluation", tiny=False, run_id="evaluation-1"):
    return client.post(
        "/api/evaluations",
        json={
            "run_id": run_id,
            "max_concurrency": 5,
            "model": "openai/gpt-6-luna",
            "reasoning_effort": "low",
            "config_version": 1,
            "claim_set": claim_set,
            "tiny": tiny,
            "round_id": None,
        },
    )


def decide(client, claim_id, decision, payout):
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "thread-1"})
    return client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reasons": "Worked in an evaluation.",
            "policy_section": "Section 5",
        },
    )


def count(table, *where):
    with db.engine().connect() as connection:
        query = select(func.count()).select_from(table).where(*where)
        return connection.execute(query).scalar_one()


def test_seeding_stores_the_answer_key_out_of_the_queue(client):
    assert count(db.held_out_claims) == 25
    assert count(db.handler_decisions) == 50
    assert count(db.handler_decisions, db.handler_decisions.c.tiny.is_(True)) == 10
    claims = client.get("/api/claims").json()
    assert len(claims) == 25
    assert not any(claim["claim_id"].startswith("CLM-11") for claim in claims)
    assert client.get("/api/claims/CLM-1101").status_code == 404


@pytest.mark.parametrize(
    ("claim_set", "tiny", "copies"),
    [("evaluation", False, 25), ("evaluation", True, 5), ("held_out", True, 5)],
)
def test_an_evaluation_copies_its_set(client, claim_set, tiny, copies):
    made = create(client, claim_set, tiny).json()
    assert made["run_id"] == "evaluation-1"
    assert len(made["claim_ids"]) == copies
    first = made["claim_ids"][0]
    assert first.endswith("-E1")
    copy = client.get(f"/api/claims/{first}").json()
    assert copy["claim_id"] == first
    assert copy["status"] == "waiting"
    assert copy["attempts"] == 0
    assert copy["evaluation_id"] == "evaluation-1"
    assert copy["customer_name"]
    run = db.runs.c
    assert count(db.runs, run.claim_set == claim_set, run.tiny.is_(tiny)) == 1


def test_the_tiny_claims_of_each_set(client):
    tiny = create(client, tiny=True).json()["claim_ids"]
    assert tiny == [
        f"{claim_id}-E1"
        for claim_id in ["CLM-1007", "CLM-1015", "CLM-1017", "CLM-1020", "CLM-1021"]
    ]
    held_out = create(client, "held_out", True, "evaluation-2").json()["claim_ids"]
    assert held_out == [
        f"{claim_id}-E2"
        for claim_id in ["CLM-1104", "CLM-1106", "CLM-1110", "CLM-1112", "CLM-1114"]
    ]


def test_a_copy_starts_as_the_claim_first_arrived(client):
    decide(client, "CLM-1007", "decline", 0)
    [copy_id] = [
        claim_id
        for claim_id in create(client, tiny=True).json()["claim_ids"]
        if claim_id.startswith("CLM-1007")
    ]
    copy = client.get(f"/api/claims/{copy_id}").json()
    original = client.get("/api/claims/CLM-1007").json()
    assert (copy["status"], copy["decision"]) == ("waiting", None)
    assert copy["story"] == original["story"]
    assert copy["items"] == original["items"]


def test_the_queue_is_left_as_it_was(client):
    before = client.get("/api/claims").json()
    copies = create(client).json()["claim_ids"]
    for copy_id in copies[:3]:
        decide(client, copy_id, "refer", 0)
    client.post(f"/api/claims/{copies[3]}/start", json={"thread_id": "t"})
    assert client.get("/api/claims").json() == before


def test_a_copy_holds_nothing_from_the_handlers_decisions(client):
    decisions = json.loads((EVALS / "decisions.json").read_text(encoding="utf-8"))
    held_out = json.loads(
        (EVALS / "held_out_decisions.json").read_text(encoding="utf-8")
    )
    create(client)
    create(client, "held_out", run_id="evaluation-2")
    for decision in decisions + held_out:
        number = 1 if decision in decisions else 2
        copy = client.get(f"/api/claims/{decision['claim_id']}-E{number}").json()
        assert not set(DECISION_FIELDS) & set(copy), decision["claim_id"]
        text = json.dumps(copy)
        assert decision["reason"] not in text
        assert decision["reason"][:40] not in text


def test_nobody_can_sign_off_a_copy(client):
    [copy_id, *_] = create(client).json()["claim_ids"]
    decide(client, copy_id, "approve", 1150.0)
    held = client.get(f"/api/claims/{copy_id}").json()
    assert held["status"] == "waiting_for_sign_off"
    response = client.post(f"/api/claims/{copy_id}/sign-off", headers=as_handler())
    assert response.status_code == 409
    assert response.json()["detail"] == (
        f"{copy_id} is a copy in an evaluation, so nobody can sign it off"
    )
    assert client.get(f"/api/claims/{copy_id}").json() == held


def test_an_evaluation_needs_a_known_set(client):
    assert create(client, "harder").status_code == 422
    assert create(client).status_code == 200
    assert create(client).status_code == 409


def test_an_evaluation_never_shows_as_the_latest_dispatch(client):
    create(client)
    assert client.get("/api/dispatches/latest").json() is None


def test_a_start_reaches_the_service_with_the_set(client, agent_calls):
    response = client.post(
        "/api/evaluations/start",
        json={"max_concurrency": 5, "claim_set": "held_out", "tiny": True},
        headers=as_handler(),
    )
    assert response.status_code == 202
    assert agent_calls.starts == [
        ("/evaluations", {"max_concurrency": 5, "claim_set": "held_out", "tiny": True})
    ]
    assert count(db.runs) == 0
