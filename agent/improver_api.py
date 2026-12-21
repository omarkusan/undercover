"""The improver's client for the backend's round operations. The claim agent's
modules never import it."""

from typing import Any

import httpx

from agent import tools


class RefusedError(Exception):
    """The backend refused, such as for a round that has ended, or has no such
    round."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def answer(response: httpx.Response) -> Any:
    """The backend's answer, or its refusal."""
    if response.status_code in {404, 409}:
        raise RefusedError(response.status_code, response.json()["detail"])
    return response.raise_for_status().json()


def post(path: str, body: dict[str, Any] | None = None) -> Any:
    with tools.backend() as client:
        return answer(client.post(path, json=body))


def get(path: str) -> Any:
    with tools.backend() as client:
        return answer(client.get(path))


def create_round(round_id: str, thread_id: str, handler_id: str) -> dict[str, Any]:
    """Record a new round, and return it with the evaluations it needs first."""
    return post(
        "/api/rounds",
        {"round_id": round_id, "thread_id": thread_id, "handler_id": handler_id},
    )


def get_round(round_id: str) -> dict[str, Any]:
    return get(f"/api/rounds/{round_id}")


def recipe(number: int) -> str:
    """The text of one version of the recipe."""
    return next(
        version["recipe"]
        for version in get("/api/recipes")
        if version["number"] == number
    )


def newest_recipe() -> int:
    """The number of the newest version of the recipe."""
    return max(version["number"] for version in get("/api/recipes"))


def models_allowed() -> list[dict[str, Any]]:
    return get("/api/settings")["models_allowed"]


def record_stage(round_id: str, stage: str, progress: int) -> None:
    post(f"/api/rounds/{round_id}/stage", {"stage": stage, "progress": progress})


def record_proposal(round_id: str, proposal: dict[str, Any]) -> None:
    post(f"/api/rounds/{round_id}/proposal", proposal)


def record_decision(
    round_id: str, decision: str, reason: str, handler_id: str
) -> dict[str, Any]:
    return post(
        f"/api/rounds/{round_id}/decision",
        {"decision": decision, "reason": reason, "handler_id": handler_id},
    )


def record_call(
    round_id: str, input_tokens: int, output_tokens: int, cost: float
) -> dict[str, Any]:
    return post(
        f"/api/rounds/{round_id}/improver-calls",
        {"input_tokens": input_tokens, "output_tokens": output_tokens, "cost": cost},
    )


def view(round_id: str) -> dict[str, Any]:
    """What the improver sees of the results."""
    return get(f"/api/rounds/{round_id}/view")


def request_evaluations(round_id: str) -> dict[str, Any]:
    return post(f"/api/rounds/{round_id}/evaluations")


def verdict(round_id: str) -> dict[str, Any]:
    return post(f"/api/rounds/{round_id}/verdict")


def finish_round(round_id: str, status: str, why: str) -> None:
    post(f"/api/rounds/{round_id}/finish", {"status": status, "why": why})
