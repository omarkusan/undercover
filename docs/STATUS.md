# Status

The pilot from `docs/PLAN.md` and the harness from `docs/PLAN_HARNESS.md` are built, and `docs/PLAN_DURABLE.md` (durable state) is under way: phases 1 to 3, the payout rules, the tracing in Langfuse and our records on Supabase, are built. One run of the UnderCover Agent works the queue, or a capped part of it. It plans the run as a to-do list the team can watch, hands each claim to a fresh claim agent, which looks up the wording and the manual section by section, and puts failures right on its own.

The backend uses Supabase when `DATABASE_URL` is in its environment, which `npm run dev` passes from `.env`. Run `npm run reset` once to create and seed the `undercover` schema.

## The backend

- `backend/`: FastAPI on SQLAlchemy Core (`backend/db.py`), with each query written once for both databases. With `DATABASE_URL` set, the records are in Supabase Postgres, in a schema of their own, `undercover`, set as the `search_path` on each connection, through a pool of at most 4 connections. Without it, they're in SQLite at `UNDERCOVER_DB`, by default `backend/undercover.db`, which the tests and the end-to-end tests use. The records of claims, policies, customers and handlers are JSON columns, and the database is seeded from `data/` when empty, with every claim waiting. It serves the claims queue, each claim in full, policies, a customer's claim history and the handlers. It never returns a customer's contact details, and no code reaches `data/evals/`.
- The claim workflow: a claim goes from waiting to in progress (`start_claim`), then to decided or, for an approval over $1,000, waiting for sign-off (`decide_claim`). `pay_claim` pays only an approved claim, only its payout, only once, and never over $1,000. That payment is made when a handler signs off (`sign_off_claim`). The backend refuses a second decision or payment, so no claim is decided or paid twice, however often a step is retried.
- Failed claims: each start counts as an attempt. `release_claim` releases a claim the agent couldn't finish. After its first attempt the claim goes back to waiting, and after its second it is left for a handler (`left_for_handler`). Either way a `problem` step on the claim says what went wrong. A claim left for a handler can still be started by its id.
- Steps: `add_step` records the agent's tool calls, results, replies and `reading` steps, and `list_steps` returns them in order.
- `backend/payout.py`: UnderCover's payout rules, from section 10 of the wording, the plan limits in `data/plans.json` and sections 6, 7 and 10 of the manual. `calculate_payout` (`POST /api/policies/{policy_id}/payout`) takes the benefit, the covered lines and what others have paid, and returns the calculation step by step, the payout and whether it needs a sign-off. The approval limit comes from `data/company.json`.
- `backend/documents.py`: the policy wording (`data/policy_wording.md`) and the claims manual (`data/claims_manual.md`), split at their numbered sections. `get_section` returns one section with its title, such as "Claims manual, section 9: Repeat claims".
- Runs: `start_run` records a run with its cap, `update_todos` replaces its to-do list (each item `to_do`, `in_progress`, `done` or `left_for_handler`), `finish_run` ends it as finished or stopped with a summary, and `get_latest_run` returns the latest run, or null before the first.
- `backend/instructions/`: the agent's instructions, written from the wording and the manual. `queue.md` covers running the queue and `claim.md` covers working a claim. `get_instructions` returns both, each with a name and a title. The claim instructions end with the contents of the wording and the manual: each section and the notes named inside it.

## The agent

- `agent/queue_agent.py`: the queue agent, `create_agent` on OpenRouter.
  - `run_queue(max_claims)` releases any claim a stopped run left in progress, starts a run, runs the queue agent, and saves its final reply as the run's summary. If the queue agent fails, the run is saved as stopped.
  - Its tools are `list_waiting_claims`, `write_todos` and `work_claim`. `work_claim` hands a waiting claim to a fresh claim agent and returns its one line. It refuses a claim that isn't waiting, and refuses a new claim once the run has worked its cap. A claim tried again doesn't count against the cap twice.
  - Its middleware tries a failed model call again up to 3 times, limits the run to 5 model calls per claim plus 10, and, through `CheckForMissedClaims`, sends the agent back when it tries to finish with claims still waiting within its cap.
- `agent/main.py`: the claim agent, `create_agent` on OpenRouter.
  - `run(claim_id, thread_id)` fetches the claim instructions, starts the claim, and reports every tool call, result, reading and reply to the backend as a step.
  - Its tools are `get_claim`, `get_policy`, `get_claim_history`, `read_section`, `calculate_payout`, `decide_claim` and `pay_claim`, all through the backend's API. `calculate_payout` is the payout tool from `labs/week2day1.ipynb`, calling the backend's payout rules.
  - Its middleware gives each model call a 60-second timeout and tries it again up to 3 times. It tries a failed tool call again twice, and stops the agent after 30 model calls.
  - `work(claim_id)` runs a fresh claim agent on a new thread. If the agent fails or stops without deciding, it releases the claim. It returns one line on how the claim ended, built from the backend's record.
- The model is `deepseek/deepseek-v4.1-flash` with low reasoning effort, or the model in `MODEL_NAME`.
- Tracing: when `LANGFUSE_PUBLIC_KEY` is set, each claim agent's run is traced in Langfuse with its `CallbackHandler`. The trace is named after the claim, and its session is `<claim id>:<thread id>`, such as `CLM-1011:6c8ae54a-...`. The command line sends any traces still waiting before it exits.
- No product code reads `.env`. `npm run agent` passes it, as `uv run --env-file .env -m agent`, and the tests remove `DATABASE_URL` and the Langfuse keys from their environment.

## The dashboard and tests

- `dashboard/`: React in the UnderCover brand, with light and dark mode following the system setting. Pages are addressed by the URL hash and refresh every 2 seconds.
  - The queue (`#/`) shows the number of claims in each of the five states (Waiting, In progress, Waiting for sign-off, Decided, Left for a handler), the agent's to-do list for the latest run, and every claim with its state, decision and payout. The to-do list shows whether the run is running, finished or stopped, when it started, its cap, how many items are done, each item with its status, and the summary when the run ends.
  - The claim page (`#/claims/<id>`) shows the claim in full, its policy and the customer's earlier claims, the agent's decision and payment, what the agent read, and the agent's steps as they happen, with any problem shown as an alert. On a claim waiting for sign-off, a handler chooses their name and signs off, which pays it.
  - The instructions page (`#/instructions`) shows the instructions for running the queue and for working a claim, exactly as the agent receives them, read only.
- `e2e/`: Playwright tests of the queue, a claim's sign-off and readings, the instructions and the to-do list. They run their own backend on port 8001, on a fresh SQLite `e2e/undercover.db` even if the shell has `DATABASE_URL`, and their own dashboard on port 5174, so they never touch the dev servers or their data.

## Running it

- `npm run dev` starts the backend on port 8000 and the dashboard on port 5173.
- With the backend running:
  - `npm run agent` works every waiting claim in one run.
  - `npm run agent -- --cap 5` (or `--max 5`) works at most five claims and leaves the rest waiting. This is the way to run a cheap trial.
  - `npm run agent -- CLM-1001` works one claim, including one left for a handler.

  A run prints one line per claim as it goes, then its summary. Only one run works at a time: a new run releases any claim left in progress.
- `npm run reset` seeds the records again, with every claim waiting. On Supabase it drops the `undercover` schema with everything in it and creates it again. On SQLite it deletes the database file. It says where it seeded, never the connection string.
- `npm run check` runs every check.

## Not built yet

- Measuring the agent's accuracy against the handlers' decisions in `data/evals/`.
- Starting a run from the dashboard, working claims in parallel, and picking up a stopped run where it left off.
- Paying, from the dashboard, a claim that was approved but not paid. The run marks it left for a handler and names it in the summary.
- Sign-in, real payments and messages to customers, as `docs/SPEC.md` says.
