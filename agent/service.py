"""The agent's service: starts dispatches, evaluations and rounds of improvement,
resumes a round after a handler's decision, and picks a claim back up as soon as a
handler signs it off."""

import os
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel, Field

from agent import dispatcher, graph, improver, main, tools
from agent import improver_api as api

BACKEND_WAIT = 30
MAX_CLAIM_AGENTS = 25


@dataclass
class Running:
    """The dispatch, evaluation or round the service is working, and when it's
    done."""

    run_id: str
    done: Future[object]


runner = ThreadPoolExecutor(max_workers=1, thread_name_prefix="run")
running: list[Running] = []
starting = threading.Lock()


def stop_running_runs(closing: threading.Event) -> None:
    """Once the backend answers, mark any dispatch, evaluation or round still
    running as stopped, since the service that worked it has gone. A round waiting
    for a handler is left waiting. Wait up to 30 seconds."""
    for _ in range(BACKEND_WAIT):
        try:
            with tools.backend() as client:
                stopped = client.post("/api/runs/stop-running").raise_for_status()
        except httpx.TransportError:
            if closing.wait(1):
                return
            continue
        for run_id in stopped.json():
            print(f"{run_id} was left running, so it's marked stopped.", flush=True)
        return
    print("The backend didn't answer, so no run was marked stopped.", flush=True)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Open the pool and set up the checkpointer's tables before the first pick-up,
    so a sign-off is paid within seconds. Mark runs left running as stopped in the
    background, so the service answers at once even while the backend starts."""
    if os.getenv("DATABASE_URL"):
        graph.checkpointer()
    closing = threading.Event()
    stopping = threading.Thread(target=stop_running_runs, args=(closing,))
    stopping.start()
    yield
    closing.set()
    stopping.join()


app = FastAPI(title="UnderCover Agent", lifespan=lifespan)


class NewDispatch(BaseModel):
    max_concurrency: int = Field(ge=1, le=MAX_CLAIM_AGENTS)


class NewEvaluation(NewDispatch):
    claim_set: Literal["evaluation", "held_out"]
    tiny: bool


class NewRound(BaseModel):
    handler_id: str = Field(min_length=1)


class RoundDecision(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str
    handler_id: str = Field(min_length=1)


def refuse_while_running() -> None:
    """Refuse while a dispatch, an evaluation or a stretch of a round is going."""
    if running and not running[-1].done.done():
        raise HTTPException(
            409,
            f"{running[-1].run_id} is running. Another dispatch, evaluation or round"
            " can start when it ends.",
        )


def start(kind: str, work: Callable[..., object], *args: object) -> dict[str, str]:
    """Start a run in the background and answer at once with its id, or refuse
    while one is going."""
    with starting:
        refuse_while_running()
        run_id = f"{kind}-{uuid4().hex[:8]}"
        running[:] = [Running(run_id, runner.submit(work, run_id, *args))]
    return {"run_id": run_id}


@contextmanager
def passing_on_refusals() -> Iterator[None]:
    """Pass on the backend's refusal, or its answer that there's no such round."""
    try:
        yield
    except api.RefusedError as refusal:
        raise HTTPException(refusal.status_code, refusal.detail) from refusal


def carry_on(claim_id: str) -> None:
    """Carry the claim on from where it stopped, and print its line."""
    print(main.work(claim_id, None), flush=True)


@app.get("/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the agent's service is running."""
    return {"status": "ok"}


@app.post("/claims/{claim_id}/pick-up", operation_id="pick_up_claim", status_code=202)
def pick_up_claim(claim_id: str, later: BackgroundTasks) -> dict[str, str]:
    """Pick a claim back up after a sign-off, and carry it on in the background."""
    later.add_task(carry_on, claim_id)
    return {"claim_id": claim_id, "status": "picking up"}


@app.post("/dispatches", operation_id="start_dispatch", status_code=202)
def start_dispatch(new: NewDispatch) -> dict[str, str]:
    """Start a dispatch with up to N claim agents at once, unless a run is going."""
    return start("dispatch", dispatcher.dispatch, new.max_concurrency)


@app.post("/evaluations", operation_id="start_evaluation", status_code=202)
def start_evaluation(new: NewEvaluation) -> dict[str, str]:
    """Start an evaluation of a labelled set with N claim agents at once."""
    return start(
        "evaluation", dispatcher.evaluate, new.max_concurrency, new.claim_set, new.tiny
    )


@app.post("/rounds", operation_id="start_round", status_code=202)
def start_round(new: NewRound) -> dict[str, str]:
    """Start a round of improvement for a handler, unless something is running."""
    with starting:
        refuse_while_running()
        round_id = f"round-{uuid4().hex[:8]}"
        with passing_on_refusals():
            created = api.create_round(round_id, str(uuid4()), new.handler_id)
        running[:] = [Running(round_id, runner.submit(improver.begin, created))]
    return {"round_id": round_id}


@app.post(
    "/rounds/{round_id}/decision", operation_id="decide_proposal", status_code=202
)
def decide_proposal(round_id: str, decision: RoundDecision) -> dict[str, str]:
    """Record a handler's approval or rejection, then resume the improver."""
    with starting:
        refuse_while_running()
        with passing_on_refusals():
            api.record_decision(
                round_id, decision.decision, decision.reason, decision.handler_id
            )
        resuming = (improver.resume, round_id, decision.decision, decision.reason)
        running[:] = [Running(round_id, runner.submit(*resuming))]
    return {"round_id": round_id}


@app.post("/rounds/{round_id}/stop", operation_id="stop_round")
def stop_round(round_id: str) -> dict[str, str]:
    """Hear that a handler stopped a round, whose work ends at its next step."""
    print(f"{round_id} was stopped by a handler.", flush=True)
    return {"round_id": round_id}
