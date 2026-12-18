"""Run the UnderCover Agent.

npm run agent                   works every waiting claim in one run
npm run agent -- --cap 5        works at most five claims, leaving the rest waiting
npm run agent -- CLM-1001       works one named claim

npm passes .env, as `uv run --env-file .env -m agent`.
"""

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor, wait

from agent import main as agent
from agent import queue_agent

STOPPED = "Stopped. The next run carries on from where this one got to."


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
        print(agent.work(claim_id, None), flush=True)
    if options.claim_ids:
        return
    max_claims = waiting_count() if options.max_claims is None else options.max_claims
    if max_claims < 1:
        print("No claims to work.")
        return
    print(queue_agent.run_queue(max_claims), flush=True)


def start(args: list[str]) -> None:
    """Run the command line on a thread of its own, so that Ctrl-C stops it at once,
    as a crash would. The next run carries on from the last step the agent saved."""
    run = ThreadPoolExecutor(max_workers=1).submit(main, args)
    try:
        while not wait([run], timeout=0.5).done:
            pass
    except KeyboardInterrupt:
        print(STOPPED, flush=True)
        agent.flush_traces()
        os._exit(130)  # the agent's threads can't be interrupted, so end them all
    agent.flush_traces()
    run.result()


if __name__ == "__main__":
    start(sys.argv[1:])
