import pytest

from backend import main, scoring


def create(client, run_id="evaluation-1", claim_set="evaluation", tiny=True):
    response = client.post(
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
    return response.json()["claim_ids"]


def work(client, claim_id, spent, answer=None):
    """Play out a claim agent's work on a copy through the API: its model cost and
    seconds spent, and its decision and payout, or none."""
    cost, seconds = spent
    thread = {"thread_id": f"thread-{claim_id}"}
    client.post(f"/api/claims/{claim_id}/start", json=thread)
    client.post(
        f"/api/claims/{claim_id}/model-calls",
        json=thread
        | {"run_id": "evaluation-1", "input_tokens": 1, "output_tokens": 1}
        | {"cost": cost},
    )
    client.post(
        f"/api/claims/{claim_id}/work-times",
        json=thread
        | {
            "run_id": "evaluation-1",
            "started_at": "2026-12-18T09:00:00+00:00",
            "finished_at": f"2026-12-18T09:00:{seconds:02d}+00:00",
        },
    )
    if answer:
        decision, payout = answer
        client.post(
            f"/api/claims/{claim_id}/decision",
            json={
                "decision": decision,
                "payout": payout,
                "reasons": f"The agent's reasons on {claim_id}.",
                "policy_section": "Section 5",
            },
        )
        if decision == "approve" and payout <= 1000:
            client.post(f"/api/claims/{claim_id}/payment", json={"amount": payout})
    else:
        for attempt in ("thread-a", "thread-b"):
            client.post(f"/api/claims/{claim_id}/start", json={"thread_id": attempt})
            client.post(
                f"/api/claims/{claim_id}/release",
                json={"thread_id": attempt, "problem": "The model failed."},
            )


@pytest.fixture
def played_out(client, monkeypatch):
    """The five tiny claims of the evaluation set, one of each kind. The handlers
    approved CLM-1007 for $50, declined CLM-1015, referred CLM-1017, and approved
    CLM-1020 for $240 and CLM-1021 for $825."""
    monkeypatch.setattr(main, "now", lambda: "2026-12-18T09:00:00+00:00")
    create(client)
    work(client, "CLM-1007-E1", (0.01, 10), ("approve", 50.0))  # right
    work(client, "CLM-1020-E1", (0.02, 20), ("approve", 300.0))  # wrong amount, $60
    work(
        client, "CLM-1021-E1", (0.03, 30), ("decline", 0.0)
    )  # wrongful decline, $1,500
    work(client, "CLM-1015-E1", (0.04, 40), ("approve", 1200.0))  # wrongful, $1,200
    work(client, "CLM-1017-E1", (0.0, 0))  # undecided, so a referral: right
    monkeypatch.setattr(main, "now", lambda: "2026-12-18T09:02:30+00:00")
    client.post("/api/runs/evaluation-1/finish", json={"status": "finished"})
    return client.get("/api/evaluations/evaluation-1").json()


def test_the_measures_match_ones_worked_out_by_hand(played_out):
    assert played_out["status"] == "finished"
    assert played_out["seconds"] == 150
    assert played_out["measures"] == pytest.approx(
        {
            "decision_accuracy": 3 / 5,
            "accuracy": 2 / 5,
            "mistake_cost": 60 + 1500 + 1200,
            "straight_through": 4 / 5,
            "cost_per_claim": 0.10 / 5,
            "seconds_per_claim": 100 / 5,
            # Four copies graded B, 2.0, by the stub judge, and the undecided one F.
            "grade": 4 * 2.0 / 5,
            "judge_cost": 4 * 0.00002,
        }
    )


def test_each_copy_is_beside_the_handlers_decision(played_out):
    claims = {claim["claim_id"]: claim for claim in played_out["claims"]}
    assert list(claims) == [
        "CLM-1007-E1",
        "CLM-1015-E1",
        "CLM-1017-E1",
        "CLM-1020-E1",
        "CLM-1021-E1",
    ]
    held = claims["CLM-1015-E1"]
    assert held["copied_from"] == "CLM-1015"
    assert held["status"] == "waiting_for_sign_off"
    assert (held["handler_decision"], held["handler_payout"]) == ("decline", 0.0)
    assert (held["decision"], held["payout"], held["paid_amount"]) == (
        "approve",
        1200.0,
        None,
    )
    assert held["reasons"] == "The agent's reasons on CLM-1015-E1."
    assert (held["right"], held["mistake_cost"]) == (False, 1200)
    assert (held["cost"], held["seconds"]) == (0.04, 40)
    undecided = claims["CLM-1017-E1"]
    assert (undecided["status"], undecided["decision"]) == ("left_for_handler", None)
    assert (undecided["right"], undecided["referred"]) == (True, True)
    wrong_amount = claims["CLM-1020-E1"]
    assert (wrong_amount["decision_right"], wrong_amount["right"]) == (True, False)
    assert wrong_amount["mistake_cost"] == 60


@pytest.mark.parametrize(
    ("given", "expected", "cost"),
    [
        (("approve", 50.0), ("approve", 50.0), 0),
        (("approve", 50.5), ("approve", 50.0), 0.5),
        (("decline", 0.0), ("approve", 825.0), 1500),
        (("approve", 1200.0), ("decline", 0.0), 1200),
        (("refer", 0.0), ("approve", 240.0), 50),
        ((None, None), ("decline", 0.0), 50),
        (("decline", 0.0), ("decline", 0.0), 0),
    ],
)
def test_the_cost_of_each_kind_of_mistake(given, expected, cost):
    answer = scoring.answer(*given)
    handler = {"decision": expected[0], "payout": expected[1]}
    assert scoring.mistake_cost(answer, handler) == cost
    assert scoring.is_right(answer, handler) == (given[0] == expected[0])


def test_the_evaluations_are_listed_newest_first(client):
    create(client, "evaluation-1")
    create(client, "evaluation-2", "held_out")
    client.post("/api/runs/evaluation-1/finish", json={"status": "finished"})
    listed = client.get("/api/evaluations").json()
    assert [run["run_id"] for run in listed] == ["evaluation-2", "evaluation-1"]
    newest, oldest = listed
    assert (newest["claim_set"], newest["tiny"], newest["claim_count"]) == (
        "held_out",
        True,
        5,
    )
    assert (newest["status"], newest["measures"]) == ("running", None)
    assert oldest["measures"]["straight_through"] == 0
    assert oldest["max_concurrency"] == 5
    assert oldest["model"] == "openai/gpt-6-luna"
    assert "claims" not in oldest


def test_a_stopped_evaluation_is_scored_with_its_copies_as_they_were(client):
    copies = create(client)
    work(client, copies[0], (0.01, 10), ("approve", 50.0))
    client.post("/api/runs/stop-running")
    stopped = client.get("/api/evaluations/evaluation-1").json()
    assert stopped["status"] == "stopped"
    assert stopped["measures"]["accuracy"] == pytest.approx(2 / 5)
    assert stopped["measures"]["straight_through"] == pytest.approx(1 / 5)


def test_only_an_evaluation_opens_on_the_scoreboard(client):
    client.post(
        "/api/dispatches",
        json={
            "run_id": "dispatch-1",
            "max_concurrency": 3,
            "model": "openai/gpt-6-luna",
            "reasoning_effort": "low",
            "config_version": 1,
            "claim_ids": [],
        },
    )
    assert client.get("/api/evaluations").json() == []
    response = client.get("/api/evaluations/dispatch-1")
    assert response.status_code == 404
    assert response.json()["detail"] == "Evaluation dispatch-1 not found"
