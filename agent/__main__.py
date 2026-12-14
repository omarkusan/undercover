"""Run the UnderCover Agent.

npm run agent                   works every waiting claim in one run
npm run agent -- --cap 5        works at most five claims, leaving the rest waiting
npm run agent -- CLM-1001       works one named claim

npm passes .env, as `uv run --env-file .env -m agent`.
"""

import argparse
import sys

from agent import main as agent
from agent import queue_agent


def waiting_count() -> int:
    """How many claims are waiting."""
    return len(queue_agent.waiting())


def main(args: list[str]) -> None:
    """Work the named claims, or run the queue, capped if asked."""
    parser = argparse.ArgumentParser(prog="npm run agent --")
    parser.add_argument("claim_ids", nargs="*", help="claims to work, by id")
    parser.add_argument(
        "--cap",
        "--max",
        dest="max_claims",
        type=int,
        metavar="N",
        help="work at most N claims, leaving the rest waiting",
    )
    options = parser.parse_args(args)
    for claim_id in options.claim_ids:
        print(agent.work(claim_id), flush=True)
    if options.claim_ids:
        return
    max_claims = waiting_count() if options.max_claims is None else options.max_claims
    if max_claims < 1:
        print("No claims to work.")
        return
    print(queue_agent.run_queue(max_claims), flush=True)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    finally:
        agent.flush_traces()
