"""The agent's service: picks a claim back up as soon as a handler signs it off."""

from fastapi import BackgroundTasks, FastAPI

from agent import main

app = FastAPI(title="UnderCover Agent")


def carry_on(claim_id: str) -> None:
    """Carry the claim on from where it stopped, and print its line."""
    print(main.work(claim_id), flush=True)


@app.get("/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the agent's service is running."""
    return {"status": "ok"}


@app.post("/claims/{claim_id}/pick-up", operation_id="pick_up_claim", status_code=202)
def pick_up_claim(claim_id: str, later: BackgroundTasks) -> dict[str, str]:
    """Pick a claim back up after a sign-off, and carry it on in the background."""
    later.add_task(carry_on, claim_id)
    return {"claim_id": claim_id, "status": "picking up"}
