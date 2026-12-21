"""Rounds of improvement played out through the API, as the agent's service plays
them, for the tests."""

from sqlalchemy import select

from backend import db
from backend.tests.sign_in import as_handler

CHANGE = {
    "kind": "change",
    "instructions": "Decide each claim as the claims manual says.",
    "model": "openai/gpt-6-luna",
    "reasoning_effort": "low",
    "reason": "A rule for each mistake.",
}
RECIPE = {"kind": "recipe", "recipe": "1. Read the results.", "reason": "Shorter."}


def new_round(client, round_id="round-1"):
    response = client.post(
        "/api/rounds",
        json={"round_id": round_id, "thread_id": f"thread-{round_id}"}
        | {"handler_id": "HND-01"},
    )
    return response.raise_for_status().json()


def refer(_claim_id):
    return ("refer", 0.0)


def as_the_handler(claim_id):
    """The decision and payout our handlers gave the claim a copy was made from."""
    decisions = db.handler_decisions.c
    with db.engine().connect() as connection:
        row = connection.execute(
            select(decisions.decision, decisions.payout).where(
                decisions.claim_id == claim_id.rsplit("-", 1)[0]
            )
        ).one()
    return (row.decision, row.payout)


def evaluation(
    run_id, claim_set="evaluation", version=1, round_id: str | None = "round-1"
):
    """The body of a whole-set evaluation of a version, as the dispatcher records it."""
    return {
        "run_id": run_id,
        "max_concurrency": 5,
        "model": "openai/gpt-6-luna",
        "reasoning_effort": "low",
        "config_version": version,
        "claim_set": claim_set,
        "tiny": False,
        "round_id": round_id,
    }


def play(client, run, decide=refer, cost=None):
    """Record an evaluation and work each of its copies through the API, with a
    model call at a cost for each if given, skipping any the backend refuses to
    start. Then finish it."""
    run_id = run["run_id"]
    created = client.post("/api/evaluations", json=run).raise_for_status()
    for claim_id in created.json()["claim_ids"]:
        thread = {"thread_id": f"thread-{claim_id}"}
        if client.post(f"/api/claims/{claim_id}/start", json=thread).status_code != 200:
            continue
        if cost is not None:
            record_call(client, run_id, claim_id, cost)
        decision, payout = decide(claim_id)
        client.post(
            f"/api/claims/{claim_id}/decision",
            json={
                "decision": decision,
                "payout": payout,
                "reasons": f"The agent's reasons on {claim_id}.",
                "policy_section": "Section 5",
            },
        ).raise_for_status()
    client.post(f"/api/runs/{run_id}/finish", json={"status": "finished"})
    return client.get(f"/api/evaluations/{run_id}").json()


def record_call(client, run_id, claim_id, cost):
    client.post(
        f"/api/claims/{claim_id}/model-calls",
        json={
            "run_id": run_id,
            "thread_id": f"thread-{claim_id}",
            "input_tokens": 100,
            "output_tokens": 10,
            "cost": cost,
        },
    ).raise_for_status()


def scored(client, version=1, round_id="round-1", decide=refer):
    """Give a version its three round runs: one on the evaluation set and two on
    the held-out set."""
    for number, claim_set in enumerate(["evaluation", "held_out", "held_out"], 1):
        run = evaluation(
            f"v{version}-{round_id}-{number}", claim_set, version, round_id
        )
        play(client, run, decide)


def approved_change(client, round_id="round-1", change=CHANGE):
    """The improver's change, proposed and approved by Dana."""
    client.post(f"/api/rounds/{round_id}/proposal", json=change).raise_for_status()
    return client.post(
        f"/api/rounds/{round_id}/decision",
        json={"decision": "approve", "reason": "", "handler_id": "HND-01"},
    ).raise_for_status()


def finish(client, round_id="round-1"):
    return client.post(
        f"/api/rounds/{round_id}/finish",
        json={"status": "finished", "why": "the improver finished"},
    )


def stop(client, round_id="round-1", handler="dana"):
    return client.post(f"/api/rounds/{round_id}/stop", headers=as_handler(handler))
