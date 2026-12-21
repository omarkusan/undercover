import json
import re
import time
from pathlib import Path

import httpx
import pytest
from fastapi.routing import APIRoute
from openrouter.errors import OpenRouterError

from backend import judge
from backend.main import app
from backend.tests.judging import answer
from backend.tests.sign_in import as_handler
from backend.tests.test_evaluations import create, decide

EVALS = Path(__file__).resolve().parents[2] / "data" / "evals"
TINY = ["CLM-1007-E1", "CLM-1015-E1", "CLM-1017-E1", "CLM-1020-E1", "CLM-1021-E1"]


def finish(client, run_id="evaluation-1"):
    response = client.post(f"/api/runs/{run_id}/finish", json={"status": "finished"})
    assert response.status_code == 200
    return client.get(f"/api/evaluations/{run_id}").json()


def decide_all(client, copies, leave_out=()):
    for copy_id in copies:
        if copy_id not in leave_out:
            decide(client, copy_id, "decline", 0.0)


def copy_in(state):
    """The copy a state is about, from the reasons `decide` gives."""
    return state["agent"]["reason"]


def test_the_letter_is_the_most_likely_grade_not_the_score_rounded():
    grade = judge.read(answer({"0": 0.4, "1": 0.0, "2": 0.3, "3": 0.3}))
    assert grade["grade"] == pytest.approx(1.5)
    assert grade["letter"] == "F"
    assert judge.read(answer())["letter"] == "B"


def test_answers_of_the_wrong_kind_are_refused():
    wrong = answer()
    wrong.answers["grade"] = wrong.answers["same_grounds"]
    with pytest.raises(ValueError, match="kinds we asked for"):
        judge.read(wrong)


def test_the_judge_compares_the_agents_reasons_with_the_handlers(
    client, stand_in_judge
):
    copies = create(client, tiny=True).json()["claim_ids"]
    decide_all(client, copies, leave_out=["CLM-1017-E1"])
    evaluation = finish(client)
    by_copy = {claim["claim_id"]: claim for claim in evaluation["claims"]}

    assert len(stand_in_judge.states) == 4
    first = stand_in_judge.states[0]
    assert set(first["handler"]) == {"decision", "reason", "reference"}
    assert first["handler"]["reference"].startswith("Policy wording, section")
    assert first["agent"] == {
        "decision": "decline",
        "reason": "Worked in an evaluation.",
        "section": "Section 5",
    }

    graded = by_copy["CLM-1007-E1"]
    assert (graded["grade"], graded["letter"]) == (pytest.approx(2.0), "B")
    assert (graded["same_grounds"], graded["same_section"]) == (0.9, 0.8)
    undecided = by_copy["CLM-1017-E1"]
    assert (undecided["grade"], undecided["letter"]) == (0.0, "F")
    assert undecided["judge_cost"] == 0.0
    assert evaluation["measures"]["grade"] == pytest.approx(4 * 2.0 / 5)


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ReadTimeout("timed out"),
        httpx.ConnectError("refused"),
        OpenRouterError("Too many requests", httpx.Response(429)),
    ],
)
def test_a_copy_the_judge_couldnt_grade_is_left_out_of_the_average(
    client, stand_in_judge, failure
):
    copies = create(client, tiny=True).json()["claim_ids"]
    for copy_id in copies:
        client.post(f"/api/claims/{copy_id}/start", json={"thread_id": "thread-1"})
        client.post(
            f"/api/claims/{copy_id}/decision",
            json={
                "decision": "decline",
                "payout": 0.0,
                "reasons": copy_id,
                "policy_section": "Section 9",
            },
        )

    def answers(state):
        if copy_in(state) == "CLM-1015-E1":
            raise failure
        if copy_in(state) == "CLM-1020-E1":
            return answer({"0": 0.0, "1": 0.0, "2": 0.0, "3": 1.0})
        return answer()

    stand_in_judge.answers = answers
    evaluation = finish(client)
    by_copy = {claim["claim_id"]: claim for claim in evaluation["claims"]}
    assert by_copy["CLM-1015-E1"]["grade"] is None
    assert by_copy["CLM-1015-E1"]["letter"] is None
    assert by_copy["CLM-1020-E1"]["letter"] == "A"
    assert evaluation["measures"]["grade"] == pytest.approx((3 * 2.0 + 3.0) / 4)


def test_a_run_where_every_call_fails_has_no_grade(client, stand_in_judge):
    copies = create(client, tiny=True).json()["claim_ids"]
    decide_all(client, copies)

    def fails(_state):
        raise httpx.ReadTimeout("timed out")

    stand_in_judge.answers = fails
    evaluation = finish(client)
    assert evaluation["measures"]["grade"] is None
    assert evaluation["measures"]["judge_cost"] == 0
    assert all(claim["grade"] is None for claim in evaluation["claims"])
    [listed] = client.get("/api/evaluations").json()
    assert listed["measures"]["grade"] is None


def test_with_model_name_set_the_judge_isnt_called(client, stand_in_judge, monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    copies = create(client, tiny=True).json()["claim_ids"]
    decide_all(client, copies, leave_out=["CLM-1017-E1"])
    evaluation = finish(client)
    assert stand_in_judge.states == []
    assert all(claim["grade"] is None for claim in evaluation["claims"])
    assert evaluation["measures"]["grade"] is None


def test_the_judges_cost_is_kept_apart_from_the_model_cost(client, stand_in_judge):
    copies = create(client, tiny=True).json()["claim_ids"]
    decide_all(client, copies)
    client.post(
        f"/api/claims/{copies[0]}/model-calls",
        json={
            "thread_id": "thread-1",
            "run_id": "evaluation-1",
            "input_tokens": 1,
            "output_tokens": 1,
            "cost": 0.01,
        },
    )
    stand_in_judge.answers = lambda _state: answer(cost=0.0003)
    evaluation = finish(client)
    assert evaluation["measures"]["judge_cost"] == pytest.approx(5 * 0.0003)
    assert evaluation["measures"]["cost_per_claim"] == pytest.approx(0.01 / 5)
    assert [claim["judge_cost"] for claim in evaluation["claims"]] == pytest.approx(
        [0.0003] * 5
    )
    assert {claim["cost"] for claim in evaluation["claims"]} == {0.01, 0.0}


def test_a_dispatch_isnt_graded(client, stand_in_judge):
    client.post(
        "/api/dispatches",
        json={
            "run_id": "dispatch-1",
            "max_concurrency": 1,
            "model": "openai/gpt-6-luna",
            "reasoning_effort": "low",
            "config_version": 1,
            "claim_ids": ["CLM-1001"],
        },
    )
    decide(client, "CLM-1001", "decline", 0.0)
    response = client.post("/api/runs/dispatch-1/finish", json={"status": "finished"})
    assert response.json()["status"] == "finished"
    assert stand_in_judge.states == []


def test_a_run_is_finished_once(client):
    create(client, tiny=True)
    finish(client)
    again = client.post("/api/runs/evaluation-1/finish", json={"status": "stopped"})
    assert again.status_code == 409


def test_finish_run_grades_25_copies_at_once(client, stand_in_judge):
    """At a tenth of the time: 25 calls of 0.9 seconds each finish within 2
    seconds, as 9-second calls would within 20, where one after another would
    take 22.5."""
    copies = create(client).json()["claim_ids"]
    decide_all(client, copies)

    def slow(_state):
        time.sleep(0.9)
        return answer()

    stand_in_judge.answers = slow
    started = time.monotonic()
    evaluation = finish(client)
    assert time.monotonic() - started < 2
    assert len(stand_in_judge.states) == 25
    assert all(claim["letter"] == "B" for claim in evaluation["claims"])


def held_out_labels():
    return json.loads((EVALS / "held_out_decisions.json").read_text(encoding="utf-8"))


def every_read(client, run_id, copies):
    """Every read operation's answer, for an evaluation and its copies."""
    copy = client.get(f"/api/claims/{copies[0]}").json()
    values = {
        "claim_id": copies,
        "run_id": [run_id],
        "number": ["1"],
        "policy_id": [copy["policy_id"]],
        "customer_id": [copy["customer_id"]],
        "document": ["wording"],
        "section": ["3"],
    }
    answers = []
    for route in app.routes:
        if not (isinstance(route, APIRoute) and "GET" in (route.methods or set())):
            continue
        paths = [route.path]
        for name in re.findall(r"{(\w+)}", route.path):
            paths = [
                path.replace(f"{{{name}}}", value)
                for path in paths
                for value in values[name]
            ]
        for path in paths:
            response = client.get(path, headers=as_handler())
            assert response.status_code == 200, path
            answers.append(response.text)
    return answers


def test_no_operation_returns_a_held_out_claims_reason_or_reference(client):
    copies = create(client, "held_out", tiny=True).json()["claim_ids"]
    decide_all(client, copies)
    finish(client)
    labels = {label["claim_id"]: label for label in held_out_labels()}
    texts = every_read(client, "evaluation-1", copies)
    for text in texts:
        assert '"reference"' not in text
        for copy_id in copies:
            label = labels[copy_id.removesuffix("-E1")]
            assert label["reason"][:40] not in text, copy_id
