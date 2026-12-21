import json

import httpx
import pytest
from sqlalchemy import select

from backend import db, improvement
from backend.tests.rounds import (
    approved_change,
    as_the_handler,
    evaluation,
    new_round,
    play,
    scored,
)
from backend.tests.sign_in import change_settings

RULES = db.read("improvement.json")
# Held-out scores of the current version. Cost and time are compared as fractions
# of these, accuracy and the grade as differences.
OLD = {"accuracy": 0.70, "grade": 2.0, "cost_per_claim": 0.010, "seconds_per_claim": 20}


@pytest.mark.parametrize(
    ("changes", "kept", "why"),
    [
        # 0.70 to 0.81 is 0.11 better, beyond the noise of 0.1. Cost up 90% and
        # time up 20% are within their tolerances of 100% and 25%.
        (
            {"accuracy": 0.81, "cost_per_claim": 0.019, "seconds_per_claim": 24},
            True,
            "accuracy improved by more than the noise",
        ),
        # $0.010 to $0.0084 is 16% cheaper, beyond the noise of 15%.
        (
            {"cost_per_claim": 0.0084},
            True,
            "cost per claim improved by more than the noise",
        ),
        (
            {"grade": 2.2, "seconds_per_claim": 16},
            True,
            "the grade and time per claim improved by more than the noise",
        ),
        # The objectives: accuracy at least 0.6 and the grade at least 1.0.
        (
            {"accuracy": 0.59, "grade": 0.9},
            False,
            "it missed the objectives on accuracy and the grade",
        ),
        # 0.11 better on accuracy, but time up 30%, beyond its tolerance of 25%.
        (
            {"accuracy": 0.81, "seconds_per_claim": 26},
            False,
            "time per claim got worse by more than the tolerance",
        ),
        # Cost up 110%, beyond its tolerance of 100%.
        (
            {"accuracy": 0.81, "cost_per_claim": 0.021},
            False,
            "cost per claim got worse by more than the tolerance",
        ),
        # 0.08 better on accuracy, 0.1 on the grade and 10% cheaper: all noise.
        (
            {"accuracy": 0.78, "grade": 2.1, "cost_per_claim": 0.009},
            False,
            "no measure improved by more than its noise",
        ),
        ({"accuracy": 0.95, "grade": None}, False, "it has no grade"),
    ],
)
def test_our_rule_keeps_or_rolls_back_on_measures_worked_out_by_hand(
    changes, kept, why
):
    assert improvement.keep_or_roll_back(OLD | changes, OLD, RULES) == (kept, why)


def test_a_grade_is_compared_only_when_the_old_version_has_one():
    new = OLD | {"grade": 0.5, "accuracy": 0.81}
    assert improvement.compare(new, OLD | {"grade": None}, RULES) == (["accuracy"], [])
    assert improvement.keep_or_roll_back(new, OLD, RULES)[0] is False


def test_with_no_held_out_scores_there_is_nothing_to_keep():
    assert improvement.keep_or_roll_back(None, OLD, RULES) == (
        False,
        "there are no held-out scores to compare",
    )


def test_a_versions_scores_count_only_its_rounds_whole_set_evaluations(client):
    new_round(client)
    counted = play(client, evaluation("round-run"), cost=0.002)
    play(client, evaluation("scoreboard-run", round_id=None), as_the_handler, 0.004)
    play(client, evaluation("tiny-run") | {"tiny": True}, as_the_handler, cost=0.008)
    held_out = [
        play(client, evaluation(f"held-out-{n}", "held_out"), cost=cost)
        for n, cost in ((1, 0.001), (2, 0.003))
    ]
    [version] = client.get("/api/configuration/versions").json()
    scores = version["scores"]
    assert scores["evaluation"] == pytest.approx(
        {name: counted["measures"][name] for name in improvement.AVERAGED}
        | {"grade": counted["measures"]["grade"], "runs": 1}
    )
    assert scores["held_out"]["runs"] == 2
    assert scores["held_out"]["cost_per_claim"] == pytest.approx(0.002)
    assert scores["held_out"]["accuracy"] == pytest.approx(
        sum(run["measures"]["accuracy"] for run in held_out) / 2
    )


def test_a_grade_averages_only_the_runs_that_have_one(client, stand_in_judge):
    new_round(client)
    play(client, evaluation("graded", "held_out"))

    def fails(_state):
        raise httpx.ConnectError("refused")

    stand_in_judge.answers = fails
    play(client, evaluation("not-graded", "held_out"))
    [version] = client.get("/api/configuration/versions").json()
    assert version["scores"]["held_out"]["grade"] == pytest.approx(2.0)


def test_the_improvers_view_holds_nothing_from_the_held_out_set_but_scores(client):
    new_round(client)
    scored(client, decide=as_the_handler)
    view = client.get("/api/rounds/round-1/view").json()
    held_out = client.get("/api/evaluations/v1-round-1-2").json()["claims"]
    text = json.dumps(view)
    for claim in held_out:
        assert claim["copied_from"] not in text
        assert claim["claim_id"] not in text
    # The references are citations, such as "Policy wording, section 5", which
    # claims in both sets share, so the reasons are what would give a claim away.
    decisions = db.handler_decisions.c
    reasons = select(decisions.reason).where(decisions.claim_set == "held_out")
    with db.engine().connect() as connection:
        held_out_reasons = connection.execute(reasons).scalars().all()
    assert len(held_out_reasons) == 25
    assert not any(reason in text for reason in held_out_reasons)
    assert view["scores"]["held_out"]["runs"] == 2
    assert view["current_version"]["number"] == 1
    assert view["rule"] == improvement.RULE
    assert view["objectives_on_the_held_out_set"] == RULES["objectives"]
    assert view["models_allowed"] == db.read("models.json")


def test_the_view_shows_the_evaluation_sets_mistakes_beside_the_handlers(client):
    new_round(client)
    scored(client)  # every copy referred
    view = client.get("/api/rounds/round-1/view").json()["evaluation_set"]
    run = client.get("/api/evaluations/v1-round-1-1").json()["claims"]
    wrong = [claim for claim in run if not claim["right"]]
    assert [claim["claim_id"] for claim in view["wrong"]] == [
        claim["copied_from"] for claim in wrong
    ]
    first = view["wrong"][0]
    assert first["agent"]["decision"] == "refer"
    assert first["handler"]["decision"] in {"approve", "decline"}
    assert first["handler"]["reason"]
    assert first["handler"]["reference"]
    assert first["judge"] == {
        "grade": pytest.approx(2.0),
        "letter": "B",
        "same_grounds": pytest.approx(0.9),
        "same_section": pytest.approx(0.8),
    }
    assert len(view["explained_least_well"]) == min(5, len(run) - len(wrong))


def test_a_round_spends_its_improver_calls_evaluations_and_judge(client):
    new_round(client)
    for cost in (0.01, 0.02):
        client.post(
            "/api/rounds/round-1/improver-calls",
            json={"input_tokens": 1000, "output_tokens": 100, "cost": cost},
        ).raise_for_status()
    run = play(client, evaluation("round-run"), cost=0.002)
    play(client, evaluation("scoreboard-run", round_id=None), cost=0.5)
    copies = len(run["claims"])
    [listed] = client.get("/api/rounds").json()
    assert listed["spent"] == pytest.approx(
        0.01 + 0.02 + copies * 0.002 + copies * 0.00002
    )


def test_an_evaluation_is_refused_when_its_estimate_is_more_than_whats_left(client):
    new_round(client)
    scored(client, round_id="round-1")
    for run_id in ("v1-round-1-1", "v1-round-1-2", "v1-round-1-3"):
        assert client.get(f"/api/evaluations/{run_id}").json()["status"] == "finished"
    client.post("/api/rounds/round-1/finish", json={"status": "finished", "why": "-"})
    new_round(client, "round-2")
    # The dearest run on Luna cost $0.01 a claim, so three runs of 25 claims could
    # cost $0.75, and $0.25 of the $0.50 limit is left after it and its judge.
    play(client, evaluation("dear", round_id="round-2"), cost=0.01)
    approved_change(client, "round-2")
    answer = client.post("/api/rounds/round-2/evaluations").json()
    assert answer["approved"] is False
    assert answer["message"] == (
        "Refused: the evaluations could cost about $0.75 and $0.25 of the round's"
        " limit is left"
    )
    assert answer["evaluations"] == []
    round_2 = client.get("/api/rounds/round-2").json()
    assert (round_2["kept"], round_2["why"]) == (
        False,
        "the round can't afford to evaluate it",
    )


def test_a_model_with_no_runs_is_estimated_from_how_much_dearer_it_is(client):
    new_round(client)
    play(client, evaluation("luna-run"), cost=0.001)
    luna, flash = "openai/gpt-6-luna", "google/gemini-3.5-flash-lite"
    with db.engine().connect() as connection:
        on_luna = improvement.estimate(connection, "held_out", luna, luna)
        on_flash = improvement.estimate(connection, "held_out", flash, luna)
    assert on_luna == pytest.approx(25 * 0.001)
    ratio = improvement.price_ratio(flash, luna)
    prices = {
        model["model"]: model["price_per_million_tokens"]
        for model in db.read("models.json")
    }
    assert ratio == max(
        prices[flash]["input"] / prices[luna]["input"],
        prices[flash]["output"] / prices[luna]["output"],
    )
    assert on_flash == pytest.approx(on_luna * ratio)


def test_a_round_keeps_its_settings_when_they_change(client):
    new_round(client)
    change_settings(client, round_spending_limit=2.0)
    round_ = client.get("/api/rounds/round-1").json()
    assert round_["settings"]["round_spending_limit"] == RULES["round_spending_limit"]
    assert round_["spending_limit"] == RULES["round_spending_limit"]
