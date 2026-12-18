"""The dispatcher: works a dispatch's claims with up to N claim agents at once.

A LangGraph graph with no model, in the style of labs/week2day4.ipynb. Each claim
keeps its own thread and saves its own progress, so the dispatcher saves none.
"""

import operator
from typing import Annotated, Any, TypedDict

from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy, Send

from agent import main, tools

RETRY_DELAY = 10.0
WORKABLE = {"in_progress", "waiting"}


class Dispatch(TypedDict):
    """What the dispatcher keeps for one run: its claims and each one's line."""

    run_id: str
    max_concurrency: int
    claims: list[str]
    lines: Annotated[list[str], operator.add]


class Job(TypedDict):
    """One claim for a claim agent to work, in its run."""

    claim_id: str
    run_id: str


def list_claims(state: Dispatch) -> dict[str, Any]:
    """Every claim in progress and every waiting claim, oldest submitted first,
    leaving out any this process is already working. Recorded with the dispatch."""
    with tools.backend() as client:
        queue = client.get("/api/claims").raise_for_status().json()
    claims = [
        claim["claim_id"]
        for claim in queue
        if claim["status"] in WORKABLE and claim["claim_id"] not in main.working
    ]
    model, effort = main.model_settings()
    with tools.backend() as client:
        client.post(
            "/api/dispatches",
            json={
                "run_id": state["run_id"],
                "max_concurrency": state["max_concurrency"],
                "model": model,
                "reasoning_effort": effort,
                "claim_ids": claims,
            },
        ).raise_for_status()
    return {"claims": claims}


def fan_out(state: Dispatch) -> list[Send] | str:
    """Send each claim to a claim agent, or finish when there are none."""
    if not state["claims"]:
        return "finish"
    return [
        Send("work_claim", Job(claim_id=claim_id, run_id=state["run_id"]))
        for claim_id in state["claims"]
    ]


def work_claim(state: Job) -> dict[str, Any]:
    """Work one claim with a claim agent, and once more if it failed and went back
    to the queue."""
    line = main.work(state["claim_id"], state["run_id"])
    if main.get_claim(state["claim_id"])["status"] == "waiting":
        line = main.work(state["claim_id"], state["run_id"])
    print(line, flush=True)
    return {"lines": [line]}


def leave_in_progress(state: Job) -> dict[str, Any]:
    """When the retries run out, leave the claim in progress with its saved
    progress, for the next dispatch to carry on. The dispatch goes on."""
    line = (
        f"{state['claim_id']} is still in progress after its retries, with its"
        " saved progress. The next dispatch carries it on."
    )
    print(line, flush=True)
    return {"lines": [line]}


def finish(state: Dispatch) -> dict[str, Any]:
    """Mark the run finished, once every claim agent is done."""
    end(state["run_id"], "finished")
    return {}


def end(run_id: str, status: str) -> None:
    with tools.backend() as client:
        client.post(
            f"/api/runs/{run_id}/finish", json={"status": status}
        ).raise_for_status()


def build() -> CompiledStateGraph[Any, Any]:
    """The dispatcher's graph: list the claims, fan out, work each, finish."""
    retry = RetryPolicy(
        max_attempts=3,
        initial_interval=RETRY_DELAY,
        retry_on=(ModelRateLimitError, ModelTimeoutError),
    )
    builder = StateGraph(Dispatch)
    builder.add_node("list_claims", list_claims)
    builder.add_node(
        "work_claim", work_claim, retry_policy=retry, error_handler=leave_in_progress
    )
    builder.add_node("finish", finish)
    builder.add_edge(START, "list_claims")
    builder.add_conditional_edges("list_claims", fan_out, ["work_claim", "finish"])
    builder.add_edge("work_claim", "finish")
    builder.add_edge("finish", END)
    return builder.compile()


def dispatch(run_id: str, n: int) -> list[str]:
    """Work every claim in progress and every waiting claim, n at once, and return
    each claim's line. If the dispatcher itself fails, the run is marked stopped."""
    start = Dispatch(run_id=run_id, max_concurrency=n, claims=[], lines=[])
    try:
        result = build().invoke(start, {"max_concurrency": n})
    except Exception as error:
        print(f"{run_id} stopped: {type(error).__name__}: {error}", flush=True)
        with tools.backend() as client:
            client.post(f"/api/runs/{run_id}/finish", json={"status": "stopped"})
        raise
    return result["lines"]
