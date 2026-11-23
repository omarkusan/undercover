"""Run the UnderCover Agent: uv run -m agent [claim id ...].

With claim ids it works those claims. Without, it works through every waiting
claim in queue order.
"""

import sys

from agent import main as agent


def waiting_claims() -> list[str]:
    """The ids of the waiting claims, in queue order."""
    with agent.backend() as client:
        claims = client.get("/api/claims").raise_for_status().json()
    return [claim["claim_id"] for claim in claims if claim["status"] == "waiting"]


def main(claim_ids: list[str]) -> None:
    """Work the claims given, or every waiting claim."""
    for claim_id in claim_ids or waiting_claims():
        print(agent.work(claim_id), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
