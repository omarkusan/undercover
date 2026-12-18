"""The agent's service: picks a claim back up as soon as a handler signs it off."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI

from agent import graph, main


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Open the pool and set up the checkpointer's tables before the first pick-up,
    so a sign-off is paid within seconds."""
    if os.getenv("DATABASE_URL"):
        graph.checkpointer()
    yield


app = FastAPI(title="UnderCover Agent", lifespan=lifespan)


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
