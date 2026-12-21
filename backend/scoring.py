"""The measures from our team's labs, of how the claim agent did against the
handlers' decisions."""

from typing import Any

WRONGFUL_DECLINE = 1500
NEEDLESS_REFERRAL = 50


def answer(decision: str | None, payout: float | None) -> dict[str, Any]:
    """The agent's answer on a claim. A claim it didn't decide counts as a referral."""
    if decision is None:
        return {"decision": "refer", "payout": 0.0}
    return {"decision": decision, "payout": payout or 0.0}


def is_right(answer: dict[str, Any], expected: dict[str, Any]) -> bool:
    """True when the decision matches the handler's, with the payout within a dollar."""
    return (
        answer["decision"] == expected["decision"]
        and abs(answer["payout"] - expected["payout"]) <= 1
    )


def mistake_cost(answer: dict[str, Any], expected: dict[str, Any]) -> float:
    """What the agent's answer costs UnderCover, against the handler's decision."""
    if answer["decision"] == expected["decision"]:
        if answer["decision"] == "approve":
            return abs(answer["payout"] - expected["payout"])
        return 0.0
    if answer["decision"] == "decline":
        return WRONGFUL_DECLINE
    if answer["decision"] == "approve":
        return answer["payout"]
    return NEEDLESS_REFERRAL


def score(claim: dict[str, Any], expected: dict[str, Any]) -> dict[str, Any]:
    """A copy's answer scored against the handler's decision on its claim."""
    given = answer(claim["decision"], claim["payout"])
    return {
        "decision_right": given["decision"] == expected["decision"],
        "right": is_right(given, expected),
        "mistake_cost": mistake_cost(given, expected),
        "referred": given["decision"] == "refer",
    }


def measures(claims: list[dict[str, Any]]) -> dict[str, float | None] | None:
    """The measures over a run's scored claims, or None if it has none."""
    if not claims:
        return None
    count = len(claims)

    def share(key: str) -> float:
        return sum(bool(claim[key]) for claim in claims) / count

    return {
        "decision_accuracy": share("decision_right"),
        "accuracy": share("right"),
        "mistake_cost": sum(claim["mistake_cost"] for claim in claims),
        "straight_through": 1 - share("referred"),
        "cost_per_claim": sum(claim["cost"] for claim in claims) / count,
        "seconds_per_claim": sum(claim["seconds"] for claim in claims) / count,
        "grade": average_grade(claims),
        "judge_cost": sum(claim["judge_cost"] or 0.0 for claim in claims),
    }


def average_grade(claims: list[dict[str, Any]]) -> float | None:
    """The judge's average grade over the claims it graded, or None if it graded
    none. A claim it couldn't grade is left out."""
    grades = [claim["grade"] for claim in claims if claim["grade"] is not None]
    return sum(grades) / len(grades) if grades else None
