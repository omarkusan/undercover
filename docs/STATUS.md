# Status

The pilot from `docs/PLAN.md` and the harness from `docs/PLAN_HARNESS.md` are built, and `docs/PLAN_DURABLE.md` (durable state) is under way: phases 1 to 5 are built: the payout rules, the tracing in Langfuse, our records on Supabase, the claim agent as a LangGraph graph with its progress saved, and the pause for a handler's sign-off with the agent's service that picks the claim back up. One run of the UnderCover Agent works the queue, or a capped part of it. It plans the run as a to-do list the team can watch, hands each claim to a fresh claim agent, which looks up the wording and the manual section by section, and puts failures right on its own. A run that's stopped partway is carried on by the next run from the last step the claim agent saved.

An approval over $1,000 waits for a handler's sign-off, and as soon as a handler signs off on the dashboard, the agent's service picks the claim back up and pays it. The backend uses Supabase when `DATABASE_URL` is in its environment, which `npm run dev` passes from `.env`. Run `npm run reset` once to create and seed the `undercover` schema.

## The backend

- `backend/`: FastAPI on SQLAlchemy Core (`backend/db.py`), with each query written once for both databases. With `DATABASE_URL` set, the records are in Supabase Postgres, in a schema of their own, `undercover`, set as the `search_path` on each connection, through a pool of at most 4 connections. Without it, they're in SQLite at `UNDERCOVER_DB`, by default `backend/undercover.db`, which the tests and the end-to-end tests use. The records of claims, policies, customers and handlers are JSON columns, and the database is seeded from `data/` when empty, with every claim waiting. It serves the claims queue, each claim in full, policies, a customer's claim history and the handlers. It never returns a customer's contact details, and no code reaches `data/evals/`.
- The claim workflow: a claim goes from waiting to in progress (`start_claim`). `decide_claim` records the decision: a decline or a referral is decided, an approval over $1,000 waits for sign-off, and an approval within the limit stays in progress until it's paid. `pay_claim` pays only an approved claim, only its payout, and over $1,000 only after a sign-off. The payment moves the claim to decided.
- Sign-offs: `sign_off_claim` lets a handler who may approve over the limit sign off a claim waiting for sign-off. It records who and when, moves the claim back to in progress, and pays nothing. Once the sign-off is committed, and after the dashboard has its answer, the backend tells the agent's service (`POST /claims/{claim_id}/pick-up` at `UNDERCOVER_AGENT`, by default `http://127.0.0.1:8002`), waiting at most 5 seconds. If the service can't be reached, the backend logs it and the sign-off stands.
- Nothing happens twice: a repeat start under the same thread, a repeat of the decision already recorded (the same decision and payout) and a repeat of the payment already made each return the claim unchanged, because a step can run again after a restart. A different decision or payment is refused, and a claim with a decision can't be started or released.
- Failed claims: each start counts as an attempt. `release_claim` releases a claim the agent couldn't finish. After its first attempt the claim goes back to waiting, and after its second it is left for a handler (`left_for_handler`). Either way a `problem` step on the claim says what went wrong. A claim left for a handler can still be started by its id.
- Steps: `add_step` records the agent's tool calls, results, replies and `reading` steps, and `list_steps` returns them in order.
- `backend/payout.py`: UnderCover's payout rules, from section 10 of the wording, the plan limits in `data/plans.json` and sections 6, 7 and 10 of the manual. `calculate_payout` (`POST /api/policies/{policy_id}/payout`) takes the benefit, the covered lines and what others have paid, and returns the calculation step by step, the payout and whether it needs a sign-off. The approval limit comes from `data/company.json`.
- `backend/documents.py`: the policy wording (`data/policy_wording.md`) and the claims manual (`data/claims_manual.md`), split at their numbered sections. `get_section` returns one section with its title, such as "Claims manual, section 9: Repeat claims".
- Runs: `start_run` records a run with its cap, `update_todos` replaces its to-do list (each item `to_do`, `in_progress`, `done` or `left_for_handler`), `finish_run` ends it as finished or stopped with a summary, and `get_latest_run` returns the latest run, or null before the first.
- `backend/instructions/`: the agent's instructions, written from the wording and the manual. `queue.md` covers running the queue and `claim.md` covers working a claim. `get_instructions` returns both, each with a name and a title. The claim instructions end with the contents of the wording and the manual: each section and the notes named inside it.

## The agent

- `agent/queue_agent.py`: the queue agent, `create_agent` on OpenRouter.
  - `run_queue(max_claims)` closes the last run as stopped if it's still marked running, starts a run, and carries on with each claim in progress that has saved progress, printing its line. These claims don't count against the cap, and a claim in progress without saved progress is released. Then it runs the queue agent, whose task names the claims carried on, and saves its final reply as the run's summary. If the queue agent fails, the run is saved as stopped.
  - Its tools are `list_waiting_claims`, `write_todos` and `work_claim`. `work_claim` hands a waiting claim to a fresh claim agent and returns its one line. It refuses a claim that isn't waiting, and refuses a new claim once the run has worked its cap. A claim tried again doesn't count against the cap twice.
  - Its middleware tries a failed model call again up to 3 times, limits the run to 5 model calls per claim plus 10, and, through `CheckForMissedClaims`, sends the agent back when it tries to finish with claims still waiting within its cap.
- `agent/graph.py`: the claim agent, a hand-written LangGraph graph in the style of `labs/week2day3.ipynb`. `ClaimState` holds the messages, the claim and thread ids, the number of model calls, and the claim's status, decision and payout as `check` read them.
  - Its nodes: `start` starts the claim under the thread, `agent` calls the model with the claim instructions, `tools` is LangGraph's `ToolNode`, `check` reads the claim back from the backend, `sign_off` waits with `interrupt()` when the backend says the claim is waiting for sign-off, and `pay` pays the approval. The graph never applies the limit itself. The interrupt carries the claim id and the payout, and the graph is resumed with the handler who signed off.
  - Retries: `RetryPolicy` tries a failed model call again up to 3 times, after 2, 4 and 8 seconds, and a failed backend call twice. The edge after `agent` goes to `check` after 30 model calls.
  - Its progress is saved after every step with `durability="sync"` by LangGraph's `PostgresSaver`, in the `undercover` schema, on a psycopg pool of at most 4 connections with the lab's settings. Its tables are set up each time a graph is built. The tests use LangGraph's in-memory checkpointer.
- `agent/tools.py`: the claim agent's tools: `get_claim`, `get_policy`, `get_claim_history`, `read_section`, `calculate_payout` and `decide_claim`, all through the backend's API. `calculate_payout` is the payout tool from `labs/week2day1.ipynb`, calling the backend's payout rules. The claim agent can't pay.
- `agent/main.py`: working one claim.
  - `run(claim_id, thread_id)` streams the graph from the start, and `carry_on(claim_id)` streams it on from its last saved step, on the claim's own thread. A graph waiting at `sign_off` is resumed with `Command(resume=...)` and the handler from the backend's record. Either way, every tool call, result, reading and reply is reported to the backend as a step.
  - `work(claim_id)` carries on a claim in progress that has saved progress, and otherwise runs it on a new thread. If the claim fails before it's decided, it releases it. A claim that fails after its decision isn't released, and its line says the next run carries on with it. It returns one line on how the claim ended, built from the backend's record.
- `agent/service.py`: the agent's service, a small FastAPI app on port 8002 with `health` and `pick_up_claim`. `pick_up_claim` answers 202 at once and carries the claim on in the background, printing its line. A claim signed off while the service was down is carried on by the next run.
- `agent/__main__.py`: the command line runs on a thread of its own, so Ctrl-C stops the run at once, claim agent included. The next run carries on from the last saved step.
- The model is `deepseek/deepseek-v4.1-flash` with low reasoning effort, or the model in `MODEL_NAME`.
- Tracing: when `LANGFUSE_PUBLIC_KEY` is set, each claim agent's run is traced in Langfuse with its `CallbackHandler`. The trace is named after the claim, and its session is `<claim id>:<thread id>`, such as `CLM-1011:6c8ae54a-...`. The command line sends any traces still waiting before it exits.
- No product code reads `.env`. `npm run agent` passes it, as `uv run --env-file .env -m agent`, and the tests remove `DATABASE_URL` and the Langfuse keys from their environment.

## The dashboard and tests

- `dashboard/`: React in the UnderCover brand, with light and dark mode following the system setting. Pages are addressed by the URL hash and refresh every 2 seconds.
  - The queue (`#/`) shows the number of claims in each of the five states (Waiting, In progress, Waiting for sign-off, Decided, Left for a handler), the agent's to-do list for the latest run, and every claim with its state, decision and payout. The to-do list shows whether the run is running, finished or stopped, when it started, its cap, how many items are done, each item with its status, and the summary when the run ends.
  - The claim page (`#/claims/<id>`) shows the claim in full, its policy and the customer's earlier claims, the agent's decision and payment, what the agent read, and the agent's steps as they happen, with any problem shown as an alert. On a claim waiting for sign-off, a handler chooses their name and presses "Sign off $1,150.00". Until the agent pays, the panel says who signed off and when, and that the agent is picking the claim back up to pay it. Once paid, it shows the payment with who signed it off and when.
  - The instructions page (`#/instructions`) shows the instructions for running the queue and for working a claim, exactly as the agent receives them, read only.
- `e2e/`: Playwright tests of the queue, a claim's sign-off and readings, the instructions and the to-do list. A sign-off goes to `e2e/agent-stand-in.mjs`, a stand-in for the agent's service on port 8003, which records each pick-up, so the tests never reach the service `npm run dev` starts. They run their own backend on port 8001, on a fresh SQLite `e2e/undercover.db` even if the shell has `DATABASE_URL`, and their own dashboard on port 5174, so they never touch the dev servers or their data.

## Running it

- `npm run dev` starts the backend on port 8000, the agent's service on port 8002 and the dashboard on port 5173, passing `.env` to the backend and the agent's service.
- With the backend running:
  - `npm run agent` works every waiting claim in one run.
  - `npm run agent -- --cap 5` (or `--max 5`) works at most five claims and leaves the rest waiting. This is the way to run a cheap trial.
  - `npm run agent -- CLM-1001` works one claim, including one left for a handler, or carries it on if it was stopped partway.

  A run prints one line per claim as it goes, then its summary. Only one run works at a time. Ctrl-C stops a run at once, and the next run closes it as stopped and carries on with its claims first.
- `npm run reset` seeds the records again, with every claim waiting. On Supabase it drops the `undercover` schema with everything in it and creates it again. On SQLite it deletes the database file. It says where it seeded, never the connection string.
- `npm run check` runs every check.

## Not built yet

- Measuring the agent's accuracy against the handlers' decisions in `data/evals/`.
- Starting a run from the dashboard, and working claims in parallel.
- Rejecting a held payout. A handler can only sign off for now.
- Sign-in, real payments and messages to customers, as `docs/SPEC.md` says.
