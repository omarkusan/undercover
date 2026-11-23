# Status

The pilot from `docs/PLAN.md` is built: the backend, the UnderCover Agent and the dashboard. The harness from `docs/PLAN_HARNESS.md` is being built: phase 1, looking things up in the manual and the wording, is done.

- `backend/`: FastAPI on SQLite (`backend/db.py`). The database is at `UNDERCOVER_DB`, by default `backend/undercover.db`, and is seeded from `data/` when empty, with every claim waiting. It serves the claims queue, each claim in full, policies, a customer's claim history and the handlers. It never returns a customer's contact details, and no code reaches `data/evals/`.
- The claim workflow: a claim goes from waiting to in progress (`start_claim`), then to decided or, for an approval over $1,000, waiting for sign-off (`decide_claim`). The agent's steps are recorded with `add_step`. `pay_claim` pays only an approved claim, only its payout, only once, and never over $1,000. That payment is made when a handler signs off (`sign_off_claim`).
- `backend/documents.py`: the policy wording (`data/policy_wording.md`) and the claims manual (`data/claims_manual.md`), split at their numbered sections. `get_section` returns one section with its title, such as "Claims manual, section 9: Repeat claims".
- `backend/instructions/claim.md`: the agent's instructions for working a claim, written from the wording and the manual. `get_instructions` returns a list of the agent's instructions, each with a name and a title. The claim instructions are followed by the contents of both documents, and that is the agent's whole system prompt.
- `agent/`: the UnderCover Agent, `create_agent` on OpenRouter. The entry point `run(claim_id, thread_id)` fetches the instructions, starts the claim, and reports every tool call, result and reply to the backend as a step. Its tools are `get_claim`, `get_policy`, `get_claim_history`, `read_section`, `decide_claim` and `pay_claim`, all through the backend's API. Each section it reads is recorded as a `reading` step.
- `dashboard/`: React in the UnderCover brand, with light and dark mode following the system setting. Pages are addressed by the URL hash. The queue (`#/`) shows the number of claims in each state and every claim with its state, decision and payout. The claim page (`#/claims/<id>`) shows the claim in full, its policy and the customer's earlier claims, the agent's decision and payment, what the agent read, and the agent's steps as they happen. On a claim waiting for sign-off, a handler chooses their name and signs off, which pays it. The instructions page (`#/instructions`) shows each of the agent's instructions under its title, exactly as the agent receives them, read only. Pages showing claims refresh every 2 seconds.
- `e2e/`: Playwright tests of the queue, a claim's sign-off and the instructions. They run their own backend on port 8001, with a fresh `e2e/undercover.db`, and their own dashboard on port 5174, so they never touch the dev servers or their data.

## Running it

- `npm run dev` starts the backend on port 8000 and the dashboard on port 5173.
- `npm run agent` works through every waiting claim in queue order, with the backend running, and prints one line per claim. `npm run agent -- CLM-1001` decides one claim. A claim left in progress by a failed run can be run again by its id. The agent uses `deepseek/deepseek-v4.1-flash` with low reasoning effort, or the model in `MODEL_NAME`.
- `npm run reset` deletes the database and seeds it again, with every claim waiting.
- `npm run check` runs every check.

## Not built yet

- Measuring the agent's accuracy against the handlers' decisions in `data/evals/`.
- Sign-in, real payments and messages to customers, as `docs/SPEC.md` says.
- The rest of the harness in `docs/PLAN_HARNESS.md`.
