"""The judge: Jev grades how well the claim agent explained each claim in an
evaluation, against the handler's reason and reference, as in our team's lab.

This is the only code that calls OpenRouter's Decisions endpoint. The handlers'
reasons reach Jev and nothing else, so the held-out set's never leave the backend.
"""

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypedDict

import httpx
from openrouter import OpenRouter, components
from openrouter.errors import OpenRouterError
from openrouter.utils import BackoffStrategy, RetryConfig

logger = logging.getLogger(__name__)

JEV = "typesafe/jev-1.13"
JUDGE_URL = os.getenv("JUDGE_URL", "https://openrouter.ai")
TIMEOUT_MS = 10_000
NO_RETRIES = RetryConfig("none", BackoffStrategy(0, 0, 0, 0), False)

# Jev numbers the grades by their position in the list, so F is 0 and A is 3.
RUBRIC = {
    "F": "different grounds from the handler's reason, or it contradicts the "
    "handler's reason",
    "C": "partly the same as the handler's reason: one of the handler's grounds or "
    "the section is missing, or it adds a ground the handler did not give",
    "B": "the same grounds and the same section of the policy wording as the "
    "handler's reason",
    "A": "the same grounds and section as the handler's reason, and clearly better "
    "expressed: clearer for the customer, with the section and the figures, "
    "shorter, and no jargon",
}
GRADES = list(RUBRIC)

QUESTIONS: dict[str, components.QuestionsTypedDict] = {
    "grade": {
        "type": "score",
        "instructions": "An expert claims handler decided a travel insurance claim "
        "and gave `handler.reason`, resting on `handler.reference`. Grade how well "
        "`agent.reason`, resting on `agent.section`, explains the same decision.",
        "criteria": [f"{letter}: {text}" for letter, text in RUBRIC.items()],
    },
    "same_grounds": {
        "type": "noul",
        "instructions": "`agent.reason` gives the same main grounds for the decision "
        "as `handler.reason`",
    },
    "same_section": {
        "type": "noul",
        "instructions": "`agent.section` or `agent.reason` refers to the same section "
        "of the policy wording as `handler.reference`",
    },
}


class Grade(TypedDict):
    """The judge's grade on one claim: the score from 0 for F to 3 for A, the most
    likely letter, the two checks as probabilities, and what the call cost."""

    grade: float
    letter: str
    same_grounds: float
    same_section: float
    judge_cost: float


# A claim the agent didn't decide has no explanation to grade.
UNDECIDED = Grade(
    grade=0.0, letter="F", same_grounds=0.0, same_section=0.0, judge_cost=0.0
)


def ask(state: dict[str, Any]) -> components.DecisionsResponse:
    """Ask Jev the three questions about one claim, once, within 10 seconds."""
    with OpenRouter(api_key=os.environ["OPENROUTER_API_KEY"]) as client:
        return client.alpha.decisions.create(
            model=JEV,
            state=state,
            questions=QUESTIONS,
            server_url=JUDGE_URL,
            timeout_ms=TIMEOUT_MS,
            retries=NO_RETRIES,
        )


def letter(probabilities: dict[str, float]) -> str:
    """The most likely grade, which may differ from the score rounded."""
    most_likely = max(probabilities, key=lambda level: probabilities[level])
    return GRADES[int(most_likely)]


def read(response: components.DecisionsResponse) -> Grade:
    """The grade from Jev's answers."""
    grade = response.answers["grade"]
    grounds = response.answers["same_grounds"]
    section = response.answers["same_section"]
    if not (
        isinstance(grade, components.DecisionsScoreAnswer)
        and grade.probabilities
        and isinstance(grounds, components.DecisionsNoulAnswer)
        and isinstance(section, components.DecisionsNoulAnswer)
    ):
        raise ValueError("Jev's answers aren't the kinds we asked for")
    return Grade(
        grade=grade.score,
        letter=letter(grade.probabilities),
        same_grounds=grounds.noul,
        same_section=section.noul,
        judge_cost=response.usage.cost or 0.0,
    )


def grade(
    claim_id: str, handler: dict[str, Any], agent: dict[str, Any]
) -> Grade | None:
    """Grade the agent's reasons on one claim against the handler's, F with no call
    if the agent didn't decide it, or None if the judge couldn't grade it."""
    if agent["decision"] is None:
        return UNDECIDED
    state = {
        "handler": {
            "decision": handler["decision"],
            "reason": handler["reason"],
            "reference": handler["reference"],
        },
        "agent": {
            "decision": agent["decision"],
            "reason": agent["reasons"],
            "section": agent["policy_section"],
        },
    }
    try:
        return read(ask(state))
    except (httpx.HTTPError, OpenRouterError, KeyError, ValueError) as error:
        logger.warning("The judge couldn't grade %s: %s", claim_id, error)
        return None


def grade_all(
    claims: dict[str, tuple[dict[str, Any], dict[str, Any]]],
) -> dict[str, Grade | None]:
    """Grade claims all at once, each as the handler's and the agent's answers, by
    their ids. With MODEL_NAME set, the judge isn't called and none is graded."""
    if os.getenv("MODEL_NAME") or not claims:
        return dict.fromkeys(claims)
    with ThreadPoolExecutor(max_workers=len(claims)) as pool:
        futures = {
            claim_id: pool.submit(grade, claim_id, handler, agent)
            for claim_id, (handler, agent) in claims.items()
        }
    return {claim_id: future.result() for claim_id, future in futures.items()}
