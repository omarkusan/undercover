import httpx
import pytest

from backend import agent_service
from backend.tests.conftest import stand_in
from backend.tests.rounds import (
    CHANGE,
    RECIPE,
    approved_change,
    as_the_handler,
    evaluation,
    finish,
    new_round,
    play,
    scored,
    stop,
)
from backend.tests.sign_in import as_handler, change_settings

HANDLER_ACTIONS = [
    ("/api/rounds/start", None),
    ("/api/rounds/round-1/stop", None),
    ("/api/rounds/round-1/approve", None),
    ("/api/rounds/round-1/reject", {"reason": "Too broad."}),
]


def current(client):
    return client.get("/api/configuration/current/agent").json()["number"]


def waiting_round(client, proposal=CHANGE):
    new_round(client)
    client.post("/api/rounds/round-1/proposal", json=proposal).raise_for_status()


@pytest.mark.parametrize(("path", "body"), HANDLER_ACTIONS)
def test_each_handler_action_needs_a_signed_in_senior_handler(
    client, agent_calls, path, body
):
    waiting_round(client)
    assert client.post(path, json=body).status_code == 401
    refused = client.post(path, json=body, headers=as_handler("marcus"))
    assert refused.status_code == 403
    assert "Marcus Oyelaran can't" in refused.json()["detail"]
    assert agent_calls.starts == []
    assert client.get("/api/rounds/round-1").json()["status"] == "waiting"


def test_a_start_reaches_the_service_with_the_handler(client, agent_calls):
    response = client.post("/api/rounds/start", headers=as_handler())
    assert response.status_code == 202
    assert agent_calls.starts == [("/rounds", {"handler_id": "HND-01"})]
    assert client.get("/api/rounds").json() == []


def test_only_one_round_is_open_at_a_time(client, agent_calls):
    new_round(client)
    response = client.post("/api/rounds/start", headers=as_handler())
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Round 1 is still open. Another round can start when it finishes or is stopped."
    )
    assert agent_calls.starts == []
    assert (
        client.post(
            "/api/rounds",
            json={"round_id": "round-2", "thread_id": "t", "handler_id": "HND-01"},
        ).status_code
        == 409
    )


def test_an_approval_and_a_rejection_go_to_the_service_with_the_handler(
    client, agent_calls
):
    waiting_round(client)
    client.post("/api/rounds/round-1/approve", headers=as_handler()).raise_for_status()
    client.post(
        "/api/rounds/round-1/reject",
        json={"reason": "Too broad."},
        headers=as_handler(),
    ).raise_for_status()
    assert agent_calls.starts == [
        (
            "/rounds/round-1/decision",
            {"decision": "approve", "reason": "", "handler_id": "HND-01"},
        ),
        (
            "/rounds/round-1/decision",
            {"decision": "reject", "reason": "Too broad.", "handler_id": "HND-01"},
        ),
    ]
    # The backend records nothing of its own: the service records the decision.
    assert client.get("/api/rounds/round-1").json()["decisions"] == []
    assert len(client.get("/api/configuration/versions").json()) == 1


def test_the_services_refusal_of_an_approval_comes_back(client, monkeypatch):
    waiting_round(client)
    detail = "dispatch-1a2b3c4d is running. Another dispatch, evaluation or round can"
    monkeypatch.setattr(
        agent_service,
        "client",
        stand_in(lambda request: httpx.Response(409, json={"detail": detail})),
    )
    response = client.post("/api/rounds/round-1/approve", headers=as_handler())
    assert (response.status_code, response.json()["detail"]) == (409, detail)


def test_a_rejection_needs_a_reason(client, agent_calls):
    waiting_round(client)
    response = client.post(
        "/api/rounds/round-1/reject", json={"reason": ""}, headers=as_handler()
    )
    assert response.status_code == 422
    assert agent_calls.starts == []


def test_a_proposal_changes_nothing_until_its_approved(client):
    waiting_round(client)
    round_ = client.get("/api/rounds/round-1").json()
    assert (round_["status"], round_["stage"]) == ("waiting", "change_waiting")
    assert round_["proposal"]["instructions"] == CHANGE["instructions"]
    assert round_["proposal"]["before"]["number"] == 1
    assert round_["proposal"]["allowed"] is True
    assert round_["proposal"]["diff"]
    assert len(client.get("/api/configuration/versions").json()) == 1
    assert current(client) == 1


def test_an_approved_change_is_tried_but_not_current(client):
    new_round(client)
    approved_change(client)
    [tried, first] = client.get("/api/configuration/versions").json()
    assert (tried["number"], tried["kept"], tried["current"]) == (2, None, False)
    assert tried["approved_by"] == "Dana Whitfield"
    assert (tried["round_id"], tried["round_number"]) == ("round-1", 1)
    assert first["round_number"] is None
    assert tried["before"]["number"] == 1
    assert current(client) == 1
    round_ = client.get("/api/rounds/round-1").json()
    assert (round_["status"], round_["stage"], round_["version_tried"]) == (
        "running",
        "improver",
        2,
    )
    [decision] = round_["decisions"]
    assert (decision["kind"], decision["decision"], decision["handler"]) == (
        "change",
        "approve",
        "Dana Whitfield",
    )
    [listed] = client.get("/api/rounds").json()
    assert listed["tried"] == {
        "model": CHANGE["model"],
        "reasoning_effort": CHANGE["reasoning_effort"],
        "reason": CHANGE["reason"],
    }
    assert listed["decisions"] == round_["decisions"]
    assert listed["started_by"] == "Dana Whitfield"


def test_a_rejection_is_recorded_with_its_reason_and_saves_nothing(client):
    waiting_round(client)
    client.post(
        "/api/rounds/round-1/decision",
        json={"decision": "reject", "reason": "Too broad.", "handler_id": "HND-01"},
    ).raise_for_status()
    round_ = client.get("/api/rounds/round-1").json()
    assert round_["decisions"][0]["reason"] == "Too broad."
    assert (round_["proposal"], round_["version_tried"]) == (None, None)
    assert len(client.get("/api/configuration/versions").json()) == 1


def test_a_round_has_one_proposal_waiting_at_a_time(client):
    new_round(client)
    decision = {"decision": "approve", "reason": "", "handler_id": "HND-01"}
    assert client.post("/api/rounds/round-1/decision", json=decision).status_code == 409
    client.post("/api/rounds/round-1/proposal", json=RECIPE).raise_for_status()
    assert client.post("/api/rounds/round-1/proposal", json=CHANGE).status_code == 409
    assert client.post("/api/rounds/round-1/verdict").status_code == 409


def test_an_approved_recipe_is_the_one_the_next_round_follows(client):
    waiting_round(client, RECIPE)
    waiting = client.get("/api/rounds/round-1").json()
    assert waiting["stage"] == "recipe_waiting"
    assert waiting["proposal"]["before"] == {"number": 1}
    assert {"kind": "added", "text": RECIPE["recipe"]}.items() <= next(
        line for line in waiting["proposal"]["diff"] if line["kind"] == "added"
    ).items()
    client.post(
        "/api/rounds/round-1/decision",
        json={"decision": "approve", "reason": "", "handler_id": "HND-01"},
    ).raise_for_status()
    finish(client).raise_for_status()
    [newest, _] = client.get("/api/recipes").json()
    assert (newest["number"], newest["recipe"]) == (2, RECIPE["recipe"])
    assert new_round(client, "round-2")["recipe"] == RECIPE["recipe"]


def test_a_change_outside_the_models_allowed_cant_be_approved(client):
    waiting_round(client, CHANGE | {"model": "openai/gpt-7"})
    response = client.post(
        "/api/rounds/round-1/decision",
        json={"decision": "approve", "reason": "", "handler_id": "HND-01"},
    )
    assert response.status_code == 409
    assert client.get("/api/rounds/round-1").json()["decisions"] == []


def test_a_round_stopped_before_its_verdict_leaves_the_current_version(client):
    new_round(client)
    approved_change(client)
    response = stop(client)
    assert response.json()["status"] == "stopped"
    assert current(client) == 1
    round_ = client.get("/api/rounds/round-1").json()
    assert (round_["kept"], round_["why"]) == (
        False,
        "the round was stopped before its verdict",
    )
    for path, body in [
        ("stage", {"stage": "improver", "progress": 0}),
        ("proposal", RECIPE),
        ("evaluations", None),
        ("verdict", None),
        ("finish", {"status": "finished", "why": "done"}),
    ]:
        assert client.post(f"/api/rounds/round-1/{path}", json=body).status_code == 409
    assert stop(client).status_code == 409
    # A model call under way when it stopped still counts.
    assert (
        client.post(
            "/api/rounds/round-1/improver-calls",
            json={"input_tokens": 1, "output_tokens": 1, "cost": 0.01},
        ).json()["status"]
        == "stopped"
    )


def test_a_stopped_rounds_evaluation_starts_no_new_claim(client):
    new_round(client)
    created = client.post("/api/evaluations", json=evaluation("e1")).json()
    stop(client)
    first = created["claim_ids"][0]
    response = client.post(f"/api/claims/{first}/start", json={"thread_id": "t"})
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "round-1 has stopped, so no new claim starts in its evaluations"
    )
    client.post("/api/runs/e1/finish", json={"status": "finished"})
    assert client.get("/api/evaluations/e1").json()["status"] == "stopped"
    assert client.post("/api/evaluations", json=evaluation("e2")).status_code == 409


def test_a_kept_version_becomes_current_and_a_stop_after_keeps_it(client):
    new_round(client)
    scored(client)  # version 1 refers every claim
    approved_change(client)
    assert client.post("/api/rounds/round-1/evaluations").json()["approved"] is True
    scored(client, version=2, decide=as_the_handler)
    verdict = client.post("/api/rounds/round-1/verdict").json()
    assert (verdict["kept"], verdict["why"]) == (
        True,
        "accuracy improved by more than the noise",
    )
    assert verdict["current_version"] == 2
    assert verdict["held_out_after"]["accuracy"] == pytest.approx(1.0)
    stop(client)
    assert current(client) == 2
    round_ = client.get("/api/rounds/round-1").json()
    assert (round_["status"], round_["kept"]) == ("stopped", True)
    assert round_["held_out_before"]["runs"] == 2


def test_a_round_works_to_its_own_copy_of_the_settings(client):
    new_round(client)
    # With this noise, accuracy from referring every claim to deciding each as
    # our handlers did wouldn't count as an improvement.
    change_settings(
        client,
        noise={
            "accuracy": 0.99,
            "grade": 0.15,
            "cost_per_claim": 0.15,
            "seconds_per_claim": 0.15,
        },
    ).raise_for_status()
    scored(client)
    approved_change(client)
    scored(client, version=2, decide=as_the_handler)
    assert client.post("/api/rounds/round-1/verdict").json()["kept"] is True


def test_a_round_that_spends_its_limit_partway_rolls_its_version_back(client):
    new_round(client)
    scored(client)
    approved_change(client)
    assert client.post("/api/rounds/round-1/evaluations").json()["approved"] is True
    # $0.10 a claim against the $0.50 limit, less the judge's $0.0015 on
    # version 1, so the fifth claim to start uses up the limit.
    run = play(client, evaluation("v2-1", version=2), cost=0.1)
    assert run["status"] == "stopped"
    assert sum(claim["decision"] is not None for claim in run["claims"]) == 5
    refused = client.post(
        f"/api/claims/{run['claims'][-1]['claim_id']}/start", json={"thread_id": "t"}
    )
    assert "has spent its limit of $0.50" in refused.json()["detail"]
    verdict = client.post("/api/rounds/round-1/verdict").json()
    assert (verdict["kept"], verdict["why"]) == (False, "its evaluations were stopped")
    assert current(client) == 1


def test_a_round_whose_version_has_its_runs_goes_straight_to_the_improver(client):
    first = new_round(client)
    assert (first["stage"], first["progress"], first["missing"]) == (
        "first_evaluations",
        0,
        ["evaluation", "held_out", "held_out"],
    )
    scored(client)
    finish(client)
    second = new_round(client, "round-2")
    assert (second["stage"], second["missing"]) == ("improver", [])
    assert client.post("/api/rounds/round-2/evaluations").json()["evaluations"] == []


def test_a_restart_stops_a_round_at_work_and_leaves_a_waiting_one(client):
    new_round(client)
    approved_change(client)
    stopped = client.post("/api/runs/stop-running").json()
    assert stopped == ["round-1"]
    assert current(client) == 1
    waiting_round_2 = new_round(client, "round-2")
    client.post("/api/rounds/round-2/proposal", json=RECIPE).raise_for_status()
    assert client.post("/api/runs/stop-running").json() == []
    assert client.get("/api/rounds/round-2").json()["status"] == "waiting"
    assert waiting_round_2["recipe"]
