"""Work one claim with the UnderCover Agent.

npm run agent -- CLM-1001       works one named claim, or carries it on

npm passes .env, as `uv run --env-file .env -m agent`. Dispatches start from the
queue page on the dashboard.
"""

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor, wait

from agent import main as agent

STOPPED = "Stopped. The claim carries on from where it got to when it's next worked."


def main(args: list[str]) -> None:
    """Work the named claims, one after another."""
    parser = argparse.ArgumentParser(prog="npm run agent --")
    parser.add_argument("claim_ids", nargs="*", help="claims to work, by id")
    options = parser.parse_args(args)
    if not options.claim_ids:
        parser.error(
            "name a claim to work, such as npm run agent -- CLM-1001."
            " Dispatches start from the queue page on the dashboard."
        )
    for claim_id in options.claim_ids:
        print(agent.work(claim_id, None), flush=True)


def start(args: list[str]) -> None:
    """Run the command line on a thread of its own, so that Ctrl-C stops it at once,
    as a crash would. The claim carries on from the last step the agent saved."""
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
