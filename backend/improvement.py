"""Rounds of improvement, as in labs/week2day5.ipynb: a version's scores, our rule
for keeping or rolling back a version, what a round has spent, and the improver's
view of the results."""

from statistics import mean
from typing import Any

from sqlalchemy import Connection, func, select

from backend import db, evaluations, reports, settings, versions

SETS: tuple[evaluations.ClaimSet, ...] = ("evaluation", "held_out")
# A version's scores come from one whole-set evaluation on the evaluation set and
# two on the held-out set, run by rounds.
RUNS_NEEDED: dict[evaluations.ClaimSet, int] = {"evaluation": 1, "held_out": 2}
RUN_ORDER: list[evaluations.ClaimSet] = ["evaluation", "held_out", "held_out"]
DIFFERENCES = ("accuracy", "grade")
FRACTIONS = ("cost_per_claim", "seconds_per_claim")
AVERAGED = (
    "decision_accuracy",
    "accuracy",
    "mistake_cost",
    "straight_through",
    "cost_per_claim",
    "seconds_per_claim",
)
NAMES = {
    "accuracy": "accuracy",
    "grade": "the grade",
    "cost_per_claim": "cost per claim",
    "seconds_per_claim": "time per claim",
}
RULE = (
    "A new version is kept when its held-out scores meet the objectives, at least "
    "one measure improves by more than its noise and none gets worse by more than "
    "its tolerance. Accuracy and the grade are compared as differences, cost and "
    "time as fractions of the old value. A version with no grade is rolled back, "
    "and so is one whose evaluations were stopped."
)


def round_runs(
    connection: Connection, number: int, claim_set: str, round_id: str | None = None
) -> list[dict[str, Any]]:
    """The whole-set evaluations that rounds ran on a version, on one set, oldest
    first, or only one round's. Scoreboard and tiny evaluations never count."""
    run = db.runs.c
    query = select(db.runs).where(
        (run.kind == "evaluation")
        & (run.config_version == number)
        & (run.claim_set == claim_set)
        & run.tiny.is_(False)
        & run.round_id.is_not(None)
    )
    if round_id:
        query = query.where(run.round_id == round_id)
    return [
        dict(row) for row in connection.execute(query.order_by(run.number)).mappings()
    ]


def average(measures: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The average of runs' measures. The grade averages the runs that have one."""
    if not measures:
        return None
    grades = [run["grade"] for run in measures if run["grade"] is not None]
    return {name: mean(run[name] for run in measures) for name in AVERAGED} | {
        "grade": mean(grades) if grades else None,
        "runs": len(measures),
    }


def finished_measures(
    connection: Connection, runs: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    return [
        reports.evaluation_report(connection, run)["measures"]
        for run in runs
        if run["status"] == "finished"
    ]


def scores(connection: Connection, number: int) -> dict[str, Any]:
    """A version's scores on each set: the average of its finished round runs."""
    return {
        claim_set: average(
            finished_measures(connection, round_runs(connection, number, claim_set))
        )
        for claim_set in SETS
    }


def all_scores(connection: Connection) -> dict[int, dict[str, Any]]:
    """Every version's scores, by its number."""
    numbers = connection.execute(select(db.config_versions.c.number)).scalars()
    return {number: scores(connection, number) for number in numbers}


def missing_runs(connection: Connection, number: int) -> list[evaluations.ClaimSet]:
    """The round evaluations a version still needs before it has its scores, by
    set: one on the evaluation set and two on the held-out set."""
    missing: list[evaluations.ClaimSet] = []
    for claim_set in SETS:
        done = [
            run
            for run in round_runs(connection, number, claim_set)
            if run["status"] == "finished"
        ]
        missing.extend(claim_set for _ in range(RUNS_NEEDED[claim_set] - len(done)))
    return missing


def compare(
    new: dict[str, Any], old: dict[str, Any], rules: dict[str, Any]
) -> tuple[list[str], list[str]]:
    """Which measures got better by more than the noise, and which got worse by more
    than the tolerance. A grade is compared only when both have one."""
    noise, tolerance = rules["noise"], rules["tolerance"]
    better, worse = [], []
    for name in DIFFERENCES:
        if new[name] is None or old[name] is None:
            continue
        if new[name] > old[name] + noise[name]:
            better.append(name)
        if new[name] < old[name] - tolerance[name]:
            worse.append(name)
    for name in FRACTIONS:
        if new[name] < old[name] * (1 - noise[name]):
            better.append(name)
        if new[name] > old[name] * (1 + tolerance[name]):
            worse.append(name)
    return better, worse


def listed(names: list[str]) -> str:
    words = [NAMES[name] for name in names]
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def keep_or_roll_back(
    new: dict[str, Any] | None, old: dict[str, Any] | None, rules: dict[str, Any]
) -> tuple[bool, str]:
    """Our rule: whether to keep a new version from its held-out scores and the
    current version's, and why."""
    if new is None or old is None:
        return False, "there are no held-out scores to compare"
    if new["grade"] is None:
        return False, "it has no grade"
    missed = [name for name, floor in rules["objectives"].items() if new[name] < floor]
    better, worse = compare(new, old, rules)
    if missed:
        return False, f"it missed the objectives on {listed(missed)}"
    if worse:
        return False, f"{listed(worse)} got worse by more than the tolerance"
    if not better:
        return False, "no measure improved by more than its noise"
    return True, f"{listed(better)} improved by more than the noise"


def round_run_ids(connection: Connection, round_id: str) -> list[str]:
    query = select(db.runs.c.run_id).where(db.runs.c.round_id == round_id)
    return list(connection.execute(query).scalars())


def spent(connection: Connection, round_id: str) -> float:
    """What a round has spent: the improver's model calls, and its evaluations'
    model calls and judge."""
    run_ids = round_run_ids(connection, round_id)

    def total(column: Any, *where: Any) -> float:
        query = select(func.coalesce(func.sum(column), 0.0)).where(*where)
        return float(connection.execute(query).scalar_one())

    return (
        total(db.improver_calls.c.cost, db.improver_calls.c.round_id == round_id)
        + total(db.model_calls.c.cost, db.model_calls.c.run_id.in_(run_ids))
        + total(db.run_claims.c.judge_cost, db.run_claims.c.run_id.in_(run_ids))
    )


def left(connection: Connection, round_: dict[str, Any]) -> float:
    """What's left of a round's spending limit."""
    limit = round_["settings"]["round_spending_limit"]
    return limit - spent(connection, round_["round_id"])


def highest_cost_per_claim(connection: Connection, model: str) -> float | None:
    """The highest model cost per claim of any evaluation on a model so far."""
    run = db.runs.c
    run_ids = connection.execute(
        select(run.run_id).where((run.kind == "evaluation") & (run.model == model))
    ).scalars()
    costs = []
    for run_id in run_ids:
        claims = reports.run_claims(connection, run_id, ("claim_id",))
        if claims:
            costs.append(sum(claim["cost"] for claim in claims) / len(claims))
    return max(costs, default=None)


def price_ratio(model: str, base: str) -> float:
    """How many times dearer a model is than another: the larger of the ratios of
    their input and output prices."""
    prices = {
        allowed["model"]: allowed["price_per_million_tokens"]
        for allowed in settings.models_allowed()
    }
    new, old = prices.get(model), prices.get(base)
    if not (new and old and old["input"] and old["output"]):
        return 1.0
    return max(new["input"] / old["input"], new["output"] / old["output"])


def estimate(
    connection: Connection, claim_set: evaluations.ClaimSet, model: str, base: str
) -> float:
    """What a whole-set evaluation on a model is likely to cost: its claims times the
    highest cost per claim seen so far for that model. A model with no runs yet
    uses the base model's, scaled by how much dearer it is."""
    claims = len(evaluations.picked(connection, claim_set, tiny=False))
    seen = highest_cost_per_claim(connection, model)
    if seen is None:
        seen = (highest_cost_per_claim(connection, base) or 0.0) * price_ratio(
            model, base
        )
    return claims * seen


def explained(connection: Connection, run: dict[str, Any]) -> dict[str, Any]:
    """From a run on the evaluation set, the claims the agent got wrong and the five
    right ones the judge graded lowest, each with the handler's decision and reason
    beside the agent's, and the judge's grade and checks."""
    reasons = evaluations.handlers_reasons(connection, run["run_id"])
    claims = reports.scored_claims(connection, run)

    def beside(claim: dict[str, Any]) -> dict[str, Any]:
        return {
            "claim_id": claim["copied_from"],
            "summary": claim["summary"],
            "agent": {
                "decision": claim["decision"],
                "payout": claim["payout"],
                "reasons": claim["reasons"],
                "section": claim["policy_section"],
            },
            "handler": reasons[claim["claim_id"]],
            "judge": {
                "grade": claim["grade"],
                "letter": claim["letter"],
                "same_grounds": claim["same_grounds"],
                "same_section": claim["same_section"],
            },
        }

    right = [claim for claim in claims if claim["right"]]
    weakest = sorted(
        right, key=lambda claim: 3.0 if claim["grade"] is None else claim["grade"]
    )[:5]
    return {
        "wrong": [beside(claim) for claim in claims if not claim["right"]],
        "explained_least_well": [beside(claim) for claim in weakest],
    }


def earlier_rounds(connection: Connection, round_id: str) -> list[dict[str, Any]]:
    """The rounds before this one, oldest first, with the version each tried."""
    version = db.config_versions.c
    rows = connection.execute(
        select(db.rounds, version.model, version.reasoning_effort, version.reason)
        .outerjoin(db.config_versions, version.number == db.rounds.c.version_tried)
        .where(db.rounds.c.round_id != round_id)
        .order_by(db.rounds.c.number)
    ).mappings()
    return [
        {
            "round": row["number"],
            "recipe_version": row["recipe_version"],
            "version_tried": row["version_tried"],
            "model": row["model"],
            "reasoning_effort": row["reasoning_effort"],
            "reason": row["reason"],
            "held_out_before": row["held_out_before"],
            "held_out_after": row["held_out_after"],
            "kept": row["kept"],
            "why": row["why"],
            "status": row["status"],
        }
        for row in rows
    ]


def view(connection: Connection, round_: dict[str, Any]) -> dict[str, Any]:
    """What the improver sees: the current version and its scores on both sets, its
    mistakes and weakest explanations on the evaluation set, the earlier rounds,
    the round's rules, what's left to spend and the models allowed. From the
    held-out set it sees the scores and nothing else."""
    number = versions.current_number(connection)
    current = versions.find(connection, db.config_versions, number)
    runs = round_runs(connection, number, "evaluation")
    finished = [run for run in runs if run["status"] == "finished"]
    rules = round_["settings"]
    return {
        "current_version": {
            "number": number,
            "instructions": current["instructions"],
            "model": current["model"],
            "reasoning_effort": current["reasoning_effort"],
        },
        "scores": scores(connection, number),
        "evaluation_set": explained(connection, finished[-1]) if finished else None,
        "earlier_rounds": earlier_rounds(connection, round_["round_id"]),
        "objectives_on_the_held_out_set": rules["objectives"],
        "noise": rules["noise"],
        "tolerance": rules["tolerance"],
        "rule": RULE,
        "spending_limit_left": round(left(connection, round_), 4),
        "models_allowed": settings.models_allowed(),
    }
