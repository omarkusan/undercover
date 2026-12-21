"""A stub judge for the tests, which never call Jev."""

from types import SimpleNamespace

import pytest
from openrouter import components

from backend import judge

# A B, as Jev answers: the score weighted by each grade's probability.
B = {"0": 0.0, "1": 0.1, "2": 0.8, "3": 0.1}


def answer(
    probabilities: dict[str, float] = B,
    same_grounds: float = 0.9,
    same_section: float = 0.8,
    cost: float = 0.00002,
) -> components.DecisionsResponse:
    """Jev's answer to the three questions, with its score worked out as Jev does."""
    score = sum(int(level) * share for level, share in probabilities.items())
    return components.DecisionsResponse.model_validate(
        {
            "model": judge.JEV,
            "answers": {
                "grade": {
                    "type": "score",
                    "score": score,
                    "probabilities": probabilities,
                },
                "same_grounds": {"type": "noul", "noul": same_grounds},
                "same_section": {"type": "noul", "noul": same_section},
            },
            "usage": {"input_tokens": 900, "output_tokens": 3, "cost": cost},
        }
    )


@pytest.fixture(autouse=True)
def stand_in_judge(monkeypatch):
    """A judge that grades every claim B, keeping each state it's asked about. A
    test can change `answers`, a function from the state to Jev's answer."""
    judged = SimpleNamespace(states=[], answers=lambda _state: answer())

    def ask(state):
        judged.states.append(state)
        return judged.answers(state)

    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.setattr(judge, "ask", ask)
    return judged
