# Plan: durable state

`docs/DURABLE.md` asks for four things before UnderCover moves to the cloud: the payout rules from the team's experiment in the product, every claim traced in Langfuse, our records on Supabase, and an agent that can wait for a handler and carry on after a restart. This plan brings in the payout rules and the tracing first, then moves the backend to Supabase, then rebuilds the claim agent as a hand-written LangGraph graph that saves its progress after every step. Last, it adds the pause for a handler's sign-off and the agent's own small web service, which picks a claim back up as soon as a handler signs off.

> **Sidenote from the brief:** For consistency with the course, please read `labs/week2day3.ipynb` and build the solution in the same style as the lab. Where the lab and this brief differ, follow the brief.

I've read the lab, and the claim graph follows its shape: the same state, nodes and edges, `add_messages`, LangGraph's `ToolNode`, `interrupt()` and `Command(resume=...)`, `PostgresSaver` with the lab's connection settings and `durability="sync"`. Where the brief asks for something different, I follow the brief. The table under "Where the lab and the brief differ" lists each case.

The plan adds one dependency, SQLAlchemy, which is already in the `server` group of `pyproject.toml` but isn't installed by `uv sync`. Everything else is installed already: LangGraph 1.2, its Postgres checkpointer with psycopg and psycopg's connection pool, and Langfuse.

## How it fits together

```
dashboard ──/api──▶ backend (FastAPI, SQLAlchemy Core) ──────▶ Supabase Postgres, schema "undercover"
 sign-off              │ once the sign-off is saved               claims, policies, customers,
                       ▼ POST /claims/{id}/pick-up                handlers, steps, runs
            the agent's service (FastAPI, port 8002)              + LangGraph's checkpoints
                       │ carries the claim on                                ▲
                       ▼                                                     │ saved after
npm run agent ──▶ queue agent ──work_claim──▶ claim graph (LangGraph) ───────┘ every step
                  (create_agent)              tools ──/api──▶ backend
                                              traced in Langfuse: one session per claim and thread
```

The main choices, and why:

1. **The payout rules belong in the backend.** The team found the agent gets payouts right far more often with a tool that applies the rules. The rules are business logic, so they become a backend operation, `calculate_payout`, and the claim agent's tool calls it. The agent still judges whether a claim is covered, which lines count and what counts as one item.
2. **One Langfuse session per claim and thread.** The trace of a claim's first run and the trace of its payment after a sign-off, perhaps days later, land in the same session, named after the claim and its thread, such as `CLM-1003:5c1e0f4a-...`. Tracing is on when the Langfuse keys are in the environment and off otherwise, so the tests never reach Langfuse.
3. **SQLAlchemy Core, one set of queries for both databases.** The backend uses Supabase when `DATABASE_URL` is set and SQLite otherwise, which is what the tests and the end-to-end tests use. Our tables, and later the checkpointer's, sit in a schema of their own, `undercover`, set as the `search_path` on each Postgres connection, so the queries never name it. A schema of its own also keeps these tables out of Supabase's public API, which serves only the `public` schema by default.
4. **The claim agent becomes a graph, and the backend stays the judge.** The graph decides nothing that the backend already decides. It asks the backend whether a claim needs a sign-off and never compares a payout with the limit itself. The backend still blocks any payment over the limit without a sign-off, whatever the agent does.
5. **Paying is the graph's job, not the model's.** The claim agent loses `pay_claim`. Every approval is paid by the graph's `pay` step: straight after the agent finishes when no sign-off is needed, and after the sign-off when it is.
6. **Saved progress makes a restart cheap, and the backend makes it safe.** With `durability="sync"`, LangGraph saves each step's checkpoint before the next step starts. After a stop, the next run picks the claim's thread up from the last saved step. A step that was cut off partway runs again, so the backend treats a repeat start, decision or payment as done and returns the claim.
7. **An approval stays in progress until it's paid.** Today an approval within the limit is "decided" at once and paid a moment later. From now on, a claim is decided only when the agent has nothing left to do on it. Then "in progress" always means there's work left, and a run that stops between a decision and its payment is carried on like any other. See "Choices for you to review".
8. **The agent's service picks a claim up after a sign-off.** The backend saves the sign-off, answers the dashboard, and then tells the agent's service, which resumes the claim's graph in the background and pays. If the service is down, the sign-off stands and the next run picks the claim up.
9. **Only `npm` passes `.env`.** The npm scripts run `uv run --env-file .env ...`, and no product code reads `.env` itself. Today `agent/main.py` loads `.env` when it's imported, so the tests would see `DATABASE_URL` and the Langfuse keys. After this change the tests never do, and `npm run check` is green with `.env` moved away. `uv run -m agent` on its own no longer sees the keys, so the way to start a run is `npm run agent`, or `uv run --env-file .env -m agent`.

### The claim graph

```
START ──▶ start ──▶ agent ◀────▶ tools        the model asked for tools, within 30 model calls
                      │
                      ▼ the model is done, or used its 30 calls
                    check                     reads the claim from the backend
                      │
      ┌───────────────┼──────────────────────────┐
      │ waiting for   │ approved within          │ declined, referred
      │ sign-off      │ the limit                │ or not decided
      ▼               │                          ▼
   sign_off           │                         END
   interrupt()        │
      │ resumed with  │
      │ the handler   ▼
      └────────────▶ pay ──▶ END
```

| Node | What it does |
|---|---|
| `start` | Starts the claim in the backend under this thread. Starting it again under the same thread counts as the same attempt. |
| `agent` | Calls the model with the claim instructions and the tools, as the lab's agent node does, and counts the model calls |
| `tools` | LangGraph's `ToolNode` with `get_claim`, `get_policy`, `get_claim_history`, `read_section`, `calculate_payout` and `decide_claim`. The backend's refusals come back to the model as the tool's result, as today. |
| `check` | Reads the claim from the backend: its status, decision and payout. (The lab's `decide` node asks the model for a structured decision. Our agent records its decision with `decide_claim`, so this node reads it back.) |
| `sign_off` | Waits with `interrupt()`, passing the claim id and the payout. It's resumed with the handler who signed off. |
| `pay` | Pays the approved payout through the backend's `pay_claim` |

The state holds the messages (with `add_messages`), the claim id, the number of model calls, and what `check` read: the status, decision and payout, plus the handler who signed off. It's named `ClaimState`, as in the lab.

The graph keeps what the middleware does today, as the brief asks:

| Middleware today | The graph |
|---|---|
| `report` sends every message to the backend as a step | The same: the graph is streamed with `stream_mode="updates"`, and each message is reported as a step, on a first run and when the graph carries on |
| `ModelRetryMiddleware`: 3 retries after 2, 4 and 8 seconds | LangGraph's `RetryPolicy` on the `agent` node, with the same retries, on any error |
| `ToolRetryMiddleware`: 2 retries | `RetryPolicy` on the `tools`, `check` and `pay` nodes: 2 retries on connection and server errors. Each step that runs again is safe, because a repeat counts as done. |
| `ModelCallLimitMiddleware`: 30 model calls | The `agent` node counts its calls, and the edge after it goes to `check` once there have been 30 |

One change: when a tool still fails after its retries, today the error goes to the model; in the graph, the claim fails and goes back in the queue. Refusals from the backend, such as "can't be decided", still go to the model.

### Where the lab and the brief differ

| The lab | This build, following the brief |
|---|---|
| The thread id is the claim id | Each attempt at a claim has a thread of its own, which the claim records. A claim that fails with an error starts afresh on a new thread. |
| The `decide` node asks the model for a structured decision | The agent records its decision with `decide_claim`, as today, and `check` reads it back from the backend |
| The `approval` node compares the payout with the limit | The graph never applies the limit. It waits when the backend says the claim needs a sign-off. |
| A `payments` table keyed on the claim id stops a second payment | The backend's `pay_claim` treats a repeat as done and refuses any other payment, as it already refuses a second one |
| The notebook resumes the graph with the handler's name | A handler signs off on the dashboard. The backend saves it and tells the agent's service, which resumes the graph with the handler from the backend's record. |
| One connection, with `search_path=lab` | A pool of at most 4 connections in each process, with `search_path=undercover`. The checkpointer's connections use the lab's settings: `autocommit=True`, `prepare_threshold=0` and `row_factory=dict_row`. |
| The payout tool calls the payout rules in the notebook | The payout tool calls the backend's `calculate_payout` |

### Claim states

The five states stay as they are, with their labels and colors. What changes is how a claim gets to some of them.

| State | How a claim gets there |
|---|---|
| `waiting` | Seeded, or released after its first failure |
| `in_progress` | A claim agent starts on it. It stays in progress after an approval until the payment is made, and goes back to in progress when a handler signs off, until the agent pays it. |
| `waiting_for_sign_off` | Approved with a payout over $1,000 |
| `decided` | Declined, referred, or approved and paid |
| `left_for_handler` | Released after its second failure |

### When something goes wrong or stops

| What happens | What the agent does |
|---|---|
| A model call fails | The `agent` node tries it again, up to 3 times |
| A call to the backend fails | The node tries it again, up to twice |
| The claim agent goes round in circles | It stops after 30 model calls, and the claim is released |
| A claim fails with an error before it's decided | It's released, as today: back in the queue after its first attempt, left for a handler after its second. Next time it starts afresh on a new thread. |
| The run is stopped partway through a claim, by a crash, a restart or Ctrl-C | The claim stays in progress with its progress saved. The next run carries on from the last saved step, on the same thread and the same attempt. |
| The run is stopped between a decision and its payment | The same. The next run carries on and pays. |
| A step that was cut off runs again | The backend treats a repeat start, decision or payment as done and returns the claim |
| The queue run itself is stopped | The next run closes it as stopped, then carries on with its claims |
| A handler signs off while the agent's service is down | The sign-off stands, and the next run carries on and pays |
| A claim fails after it's decided, while its payment is being made | It isn't released, so it's never decided again. The next run carries on and pays. |

### The API

The rules stay the same: an `operation_id`, a one-line docstring, no optional inputs, 404 for an unknown id, 422 for invalid input, and 409 with a plain message for an operation the claim's state doesn't allow. The OpenAPI test also checks the models inside a request from now on, such as each line of a payout.

New in the backend:

| Operation | Method and path | Input | Used by |
|---|---|---|---|
| `calculate_payout` | `POST /api/policies/{policy_id}/payout` | `benefit`, `lines` (each with `description`, `amount`, `quantity`, `kind`, `nights` and `hours`), `paid_by_others` | Claim agent |

Changed in the backend:

- `start_claim`: a repeat start under the same thread on a claim in progress returns the claim without counting a new attempt. A claim that has a decision can't be started.
- `decide_claim`: an approval within the limit stays in progress until it's paid. A repeat of the decision already recorded, with the same decision and payout, returns the claim unchanged. A different decision on a decided claim is refused.
- `pay_claim`: a repeat of the payment already made returns the claim, which stays paid once. The payment moves the claim to decided. Over the limit, it still pays only after a sign-off.
- `sign_off_claim`: records who signed off and when, moves the claim to in progress, and no longer pays. Once the sign-off is saved, the backend tells the agent's service.
- `release_claim`: refused on a claim that has a decision.

The agent's service, at `UNDERCOVER_AGENT` or `http://127.0.0.1:8002`, follows the same rules:

| Operation | Method and path | Input | Used by |
|---|---|---|---|
| `health` | `GET /health` | | Checking the service is up |
| `pick_up_claim` | `POST /claims/{claim_id}/pick-up` | | Backend, after a sign-off |

`pick_up_claim` answers 202 at once and carries the claim on in the background.

### Connections to Supabase

The free plan allows 15 connections at once through the session pooler, across every process.

| Process | Connects through | At most |
|---|---|---|
| The backend | SQLAlchemy's pool | 4 |
| The agent's service | The checkpointer's pool | 4 |
| A run, `npm run agent` | The checkpointer's pool | 4 |
| In all | | 12 |

The dashboard reaches Supabase only through the backend, and the tests never reach it. A notebook from the lab that's still connected counts too, so I close the lab's kernels before the live checks.

## Phase 1: The payout rules

**What it builds**

- `backend/payout.py`: the rules from `labs/week2day1_payout.py`, which follow section 10 of the wording, the plan limits in `data/plans.json` and sections 6, 7 and 10 of the manual. One change from the lab: the approval limit comes from `data/company.json`, not a number in the code, and `backend/main.py` takes it from the same place.
- `calculate_payout`: takes the benefit, the lines and what others have paid, works out the payout on the policy's plan, and returns the calculation step by step, the payout and whether it needs a sign-off. Every field of a line is required, by the API rules: the agent sends a quantity of 1 and zero nights and hours when they don't apply.
- The claim agent's tool `calculate_payout(policy_id, benefit, lines, paid_by_others)`: the lab's tool, with its descriptions and its defaults, so the model can leave out what doesn't apply. It sends every field to the backend and returns the backend's answer, refusals included. Its calls and results are recorded as steps, like every other tool.
- The claim instructions: work out the payout of an approved claim with `calculate_payout` and record the payout it returns. The agent still reads section 6 of the manual first, which says which lines count and what counts as one item.

**Success criteria**

- [x] `uv run pytest backend` passes, with tests that:
  - [x] a suitcase at $239.99 and three T-shirts at $74.97 (a quantity of 3) under baggage on POL-2001 (Premium), with $100.00 paid by the airline, pay $164.96: the two lines, less $100.00, less the $50.00 deductible
  - [x] a $400.00 jacket under baggage on POL-2001 is limited to the $300.00 per-item limit and pays $250.00
  - [x] a $1,200.00 hospital bill under emergency medical on POL-2001 pays $1,150.00 and needs a sign-off, and a $1,050.00 bill pays $1,000.00 and doesn't
  - [x] whether a payout needs a sign-off follows the limit in our settings: with the limit raised to $2,000.00 in the test, $1,150.00 doesn't
  - [x] an unknown policy returns 404, and an unknown benefit or kind, or a line without its quantity, returns 422
  - [x] the OpenAPI test passes, including its new check of the models inside a request
- [x] `uv run pytest agent` passes on a stub model: a scripted `calculate_payout` with the suitcase and the T-shirts, leaving out the quantity of the suitcase, gets back a payout of $164.96, and its call and result are recorded as steps.
- [x] With the dev backend running, `curl -s -X POST localhost:8000/api/policies/POL-2001/payout` with the suitcase and T-shirts returns the calculation and a payout of 164.96.
- [x] `npm run check` passes.

## Phase 2: Tracing in Langfuse

**What it builds**

- In `agent/main.py`, the tracing for one claim on one thread: Langfuse's `CallbackHandler`, as in `labs/week2day1.ipynb`, the session id `<claim id>:<thread id>` in the run's metadata as `langfuse_session_id`, and the claim id as the trace's name. The claim agent runs with it. When `LANGFUSE_PUBLIC_KEY` isn't set, there's no handler and nothing is sent.
- The command line sends any traces still waiting to Langfuse before it exits.
- `.env`: `agent/main.py` no longer loads it, and `npm run agent` becomes `uv run --env-file .env -m agent`. The tests' setup removes `DATABASE_URL` and the Langfuse keys from the environment, in case the shell has them.

**Success criteria**

- [x] `uv run pytest agent` passes on stub models: with no Langfuse keys, a claim's run has no callbacks. With the keys set, and the handler replaced by a stand-in, the run's config carries the handler, the session id `CLM-1001:thread-1` and the trace name `CLM-1001`.
- [x] `npm run check` passes with `.env` moved aside, and I put it back afterwards.
- [x] One run with the real model: after `npm run reset`, with the dev backend running, `npm run agent -- CLM-1011` (the lost suitcase, where the payout is easy to get wrong) finishes with a decision. Its steps include a `calculate_payout` call and its result. Through Langfuse's API, the session `CLM-1011:<thread>` has a trace with the model calls and the tool calls, including `calculate_payout`. (Langfuse Cloud removed its v3 traces API on November 16, 2026, so I read sessions through the v2 observations API, grouped by trace.)
- [x] `npm run check` passes.

## Phase 3: Our records on Supabase

**What it builds**

- SQLAlchemy added to the project's dependencies.
- `backend/db.py` on SQLAlchemy Core:
  - The tables are SQLAlchemy `Table`s with the same columns as today. The records of claims, policies, customers and handlers are JSON columns, so the backend reads them without parsing them itself.
  - The `queue` view goes, because its JSON functions differ between SQLite and Postgres. The queue becomes a query that joins each claim to its customer through SQLAlchemy's JSON paths, which work on both.
  - Runs get a number, like steps, and the latest run is the one with the highest number. Today it's found by SQLite's `rowid`, which Postgres doesn't have.
- The connection: with `DATABASE_URL` set, Postgres through psycopg, with `search_path=undercover`, a pool of at most 4 connections and a check of each connection before use, because a hosted database closes idle ones. Without it, SQLite at `UNDERCOVER_DB`, with a connection for each request, as today.
- `setup()` creates the `undercover` schema on Postgres, then the tables, and seeds them when they're empty. The backend runs it when it starts, as today. `npm run dev:backend` passes `.env`, with `uv run --env-file .env`.
- `npm run reset` (`uv run --env-file .env -m backend.db`): on SQLite it deletes the database file, and on Postgres it drops the `undercover` schema with everything in it and creates it again. Then it seeds. It reports where it seeded as "Supabase, schema undercover", never the connection string, which holds the password.
- `backend/main.py`: every query rewritten with SQLAlchemy Core, written once for both databases. The API doesn't change.
- The end-to-end tests' backend gets an empty `DATABASE_URL`, so they stay on SQLite even if the shell has one.

**Success criteria**

- [x] `uv run pytest backend` passes on SQLite with no change to the existing tests, apart from the two that wrote to SQLite with raw SQL, which now write through SQLAlchemy, plus a test that the engine for a Postgres URL uses psycopg, at most 4 connections and the `undercover` search path, without connecting to anything.
- [x] `npm run reset` prints that it seeded 25 claims, 50 policies, 49 customers and 3 handlers into Supabase.
- [x] Through the Supabase MCP server: the `undercover` schema has the tables `claims`, `policies`, `customers`, `handlers`, `steps` and `runs`. `select status, count(*) from undercover.claims group by status` returns 25 waiting. No new tables are in `public`.
- [x] With `npm run dev` running on Supabase:
  - [x] `curl -s localhost:8000/api/claims` returns 25 claims, all waiting, CLM-1001 first, and `curl -s localhost:8000/api/claims/CLM-1001` returns Maya Patel's claim.
  - [x] Against the backend with curl: start CLM-1002, approve $1,150.00, then try to pay $1,150.00. The payment returns 409. Sign off as HND-01, and the claim is decided and paid, as it is until phase 5. Then `npm run reset`.
  - [x] In the browser with the Playwright MCP server, the queue shows 25 claims and the CLM-1001 page loads.
  - [x] With the queue open and refreshing, starting the backend adds no more than 4 connections whose user is postgres in `pg_stat_activity`, through the Supabase MCP server. (It held 4, through Supavisor, with 30 requests at once.)
- [x] `npm run check` passes with `.env` moved aside, and I put it back afterwards.

## Phase 4: The claim agent as a graph, with its progress saved

**What it builds**

- The backend, so nothing happens twice: the changes to `start_claim`, `decide_claim`, `pay_claim` and `release_claim` listed under "The API". An approval within the limit stays in progress until it's paid. In this phase, a sign-off still pays, as today.
- `agent/tools.py`: the claim agent's tools, moved out of `agent/main.py`, without `pay_claim`.
- `agent/graph.py`: the claim graph described above, without the `sign_off` node, which comes in phase 5. For now, an approval over the limit ends at `check`, waiting for a sign-off. Also the checkpointer: LangGraph's `PostgresSaver` on a psycopg pool of at most 4 connections in the `undercover` schema, with the lab's connection settings. `setup()` creates its tables the first time and does nothing after that. It runs each time a graph is built, because `npm run reset` drops the tables with the schema. The agent needs `DATABASE_URL`, and the tests give it LangGraph's in-memory checkpointer, shared across the agents a test builds, as a restart would find it in Supabase.
- `agent/main.py`:
  - `run(claim_id, thread_id)` builds the graph with the claim instructions and streams it from the start, with `durability="sync"` and the tracing from phase 2, reporting each message as a step.
  - `carry_on(claim_id)` picks a claim in progress up from its saved progress, on its own thread: it streams the graph on from its last saved step and reports the new steps.
  - `work(claim_id)` carries a claim in progress on when it has saved progress, and otherwise runs it on a new thread. As today, it releases a claim that fails before it's decided, and returns one line from the backend's record. A claim that fails after it's decided isn't released. Its line says "not paid yet. The next run carries on with it."
- `run_queue(max_claims)`, before the queue agent starts:
  1. closes the last run as stopped if it's still marked running, with the summary "This run stopped before it finished. The next run carried on with its claims."
  2. starts its own run
  3. carries on with each claim in progress that has saved progress, printing each one's line. These claims don't count against the cap. A claim in progress without saved progress is released, by the two-attempt rule, as today.
  4. gives the queue agent its task, which names the claims carried on and their lines, so the summary can mention them
- The claim instructions: the agent no longer pays. Once it records an approval, UnderCover's system pays it, after a handler's sign-off when the payout is over $1,000.00. The queue instructions: a claim whose line says the next run carries on with it stays `to_do` and is named in the summary, and claims carried on at the start of the run are mentioned too.

- Added during the build: the command line runs the run on a thread of its own, and on Ctrl-C it sends its traces and exits at once, as a crash would. The first live check showed why: the queue agent runs `work_claim` on a worker thread, and on macOS a thread waiting for another can't be interrupted, so Ctrl-C only took effect once the claim agent had finished the claim. Now Ctrl-C stops the claim agent partway, and the next run carries on from its last saved step.

**Why this way**: The stream that reports each step is the same on a first run and when the graph carries on, so the claim page shows every step either way. The checkpointer is only the agent's own memory. UnderCover's records still go only through the backend's API.

**Success criteria**

- [x] `uv run pytest backend` passes, with tests that:
  - [x] starting a claim in progress again under the same thread returns it without a new attempt, and under a new thread counts a new attempt, as today
  - [x] a repeat decision, with the same decision and payout, returns the claim unchanged, and a different decision or payout on a decided claim returns 409
  - [x] a repeat payment returns the claim, paid once
  - [x] an approval of $420.00 stays in progress until it's paid, then is decided
  - [x] releasing, or starting, a claim that has a decision returns 409 and changes nothing
- [x] `uv run pytest agent` passes on stub models with the in-memory checkpointer:
  - [x] An approval of $420.00 is paid by the `pay` step: the claim ends decided and paid $420.00, with its steps recorded as today. The claim agent's tools don't include `pay_claim`, and a model that calls it anyway is told it isn't a valid tool.
  - [x] An approval of $1,250.00 ends waiting for a sign-off and unpaid.
  - [x] A decline ends decided with no payment, and the `pay` step never runs.
  - [x] The harness tests from the last build pass on the graph: a model error tried again, a claim that keeps failing back in the queue and then left for a handler, a claim agent stopped at 30 model calls, and a backend call that fails once tried again.
  - [x] A claim stopped partway carries on from its last step: a model that stops the run (with `KeyboardInterrupt`) after `get_claim` and `get_policy` leaves the claim in progress with 1 attempt. The next `work` carries on on the same thread: the model's first call already holds the claim and the policy, the claim keeps 1 attempt, and it's decided once. The steps before the stop aren't recorded twice.
  - [x] A claim stopped between its decision and its payment is carried on and paid once, and the model isn't asked again.
  - [x] A claim that fails with an error starts afresh: it's released, and the next `work` starts a new thread with 2 attempts.
  - [x] `run_queue` closes a run left running as stopped, carries on a claim stopped partway before the queue agent starts, outside the cap, and names it in the queue agent's task. A claim in progress without saved progress is released.
  - [x] The graph has the nodes `start`, `agent`, `tools`, `check` and `pay`.
  - [x] Ctrl-C stops the command line at once with exit code 130, after it says the next run carries on and sends its traces.
- [x] A live stop and carry-on with the real model. After `npm run reset`, with `npm run dev` running and no notebook connected:
  - [x] `npm run agent -- --cap 1` starts on the oldest claim, CLM-1001. Once its first steps are on the claim page, I stop the run with Ctrl-C. CLM-1001 is in progress with 1 attempt, and the Supabase MCP server shows checkpoints for its thread in `undercover.checkpoints`.
  - [x] `npm run agent -- --cap 1` again: its first line is CLM-1001, carried on with the same thread and still 1 attempt, decided once, and paid if it's an approval within the limit. Then it works one more claim. The first run is closed as stopped.
- [x] `npm run check` passes.

## Phase 5: Waiting for a sign-off, and the agent's service

**What it builds**

- The `sign_off` node: after `check`, when the backend says the claim is waiting for sign-off, the graph waits with `interrupt()`, passing the claim id and the payout. The claim's progress is saved, and `work` reports the claim as waiting for a handler's sign-off. When the graph is resumed, the node takes the handler who signed off, and the graph goes on to `pay`. On a resume LangGraph runs the interrupted node again from the top, as the lab shows, which is why the payment is a node of its own.
- The backend's `sign_off_claim`: a handler who may approve over the limit signs off a claim waiting for sign-off. It records who and when and moves the claim to in progress. It commits that, and only then, after it has answered the dashboard, tells the agent's service with `POST /claims/{claim_id}/pick-up`, waiting at most a few seconds. If the service can't be reached, the backend logs it, and the sign-off stands.
- `agent/service.py`, the agent's service: a small FastAPI app with `health` and `pick_up_claim`, which answers 202 and carries the claim on in the background. `carry_on` resumes a graph waiting at `sign_off` with `Command(resume=...)` and the handler from the backend's record. A graph stopped anywhere else carries on from its last step.
- A run of the queue carries on with claims signed off while the agent was away, because a signed-off claim is in progress.
- `npm run dev` starts the backend, the agent's service (`uv run --env-file .env -m uvicorn agent.service:app --port 8002`, reloading when `agent/` changes) and the dashboard.
- The dashboard's decision panel:
  - on a claim waiting for sign-off, the button reads "Sign off $1,150.00"
  - after the sign-off, before the payment: "Signed off by Dana Whitfield on Dec 13, 2026, 10:42 AM. The agent is picking the claim back up to pay it."
  - once paid: "Paid $1,150.00 on Dec 13, 2026, 10:42 AM. Signed off by Dana Whitfield on Dec 13, 2026, 10:42 AM."
- The end-to-end tests: `e2e/agent-stand-in.mjs`, a stand-in for the agent's service on port 8003, which Playwright starts. It answers `health`, records each pick-up, and lists them. The end-to-end backend sends its pick-ups there, so they never reach the service `npm run dev` starts.

**Success criteria**

- [x] `uv run pytest backend` passes, with tests that:
  - [x] a sign-off by HND-01 records the handler and the time, moves the claim to in progress, and pays nothing
  - [x] a payment over the limit returns 409 before the sign-off and pays after it, moving the claim to decided
  - [x] the agent's service is told about the sign-off only once it's saved: a stand-in for the service reads the claim on a connection of its own and finds it signed off
  - [x] with the agent's service unreachable, the sign-off still answers 200 and stands
  - [x] signing off a claim that isn't waiting for sign-off, or as a handler who can't approve over the limit, returns 409, and an unknown handler returns 404
- [x] `uv run pytest agent` passes on stub models with the in-memory checkpointer:
  - [x] The pause before a payout over the limit: a scripted approval of $1,250.00 stops at `sign_off`, with the claim id and payout in the interrupt. The claim is waiting for sign-off and unpaid, and the line says so.
  - [x] A sign-off resumes the claim and pays it once: the backend's sign-off reaches the agent's service, which carries the claim on. The claim ends decided and paid $1,250.00, signed off by HND-01 with the time, and the model isn't called again. A second pick-up pays nothing more.
  - [x] A claim signed off while the agent's service is away is carried on by the next run, and paid once.
  - [x] The service's operations follow the API rules.
  - [x] The graph now has the `sign_off` node too.
- [x] Vitest passes for the button, the panel after a sign-off and the paid panel with the handler and the time. Dashboard coverage stays at least 80%.
- [x] `e2e/claim.spec.ts` passes: after the API approves $1,150.00 on CLM-1002, signing off in the page as Dana Whitfield shows the claim In progress, signed off by Dana Whitfield, and the stand-in on port 8003 records a pick-up for CLM-1002. Paying through the API, as the agent would, shows the claim Decided, paid $1,150.00, with the handler and the time.
- [x] `npm run dev` starts all three, and `curl -s localhost:8002/health` answers.
- [x] A live sign-off with the real model. After `npm run reset`, with `npm run dev` running, `npm run agent -- CLM-1003` (the fractured wrist, $3,800.00 claimed) waits for a sign-off. In the browser with the Playwright MCP server, I sign off as Dana Whitfield. Within five seconds, without a reload, the claim shows paid with the handler and the time, on the same thread and decided once. (Approved at $3,750.00, signed off at 21:48:51 and paid at 21:48:53. The page showed it paid 4.2 seconds after the click.)
- [x] `npm run check` passes.

## Phase 6: The trial and the documents

**What it builds**

- `docs/SPEC.md`: its section on working the queue describes the product as it now is. An approval over $1,000 waits for a handler's sign-off, and the agent picks the claim back up and pays it when the handler signs off. A run first carries on with claims that were stopped or signed off while the agent was away, from where they got to. A repeated step never decides or pays a claim twice. Its Rules stay as they are.
- `docs/TECH_STACK.md`: the backend on SQLAlchemy Core, with Supabase or SQLite. The claim agent as a hand-written LangGraph graph, with its progress saved by the Postgres checkpointer. The queue agent on `create_agent`. The payout tool, the tracing in Langfuse, and the agent's service as its own part beside the queue agent, the claim agent and the command line. (The brief puts the service beside "the three in `docs/CODE_STANDARDS.md`", but our `CODE_STANDARDS.md` doesn't list the agent's parts, so I describe them in `TECH_STACK.md`, where they are today.)
- `docs/PROCESS.md`: `npm run dev` starts three servers and passes `.env`, the tests never see it, and the end-to-end tests use a stand-in for the agent's service.
- `docs/STATUS.md`: what's built and how to run it, including `npm run reset` on Supabase and what's not built yet.

- Added during the build, from the first trial run:
  - Supabase closed every connection at once partway through the run. The backend's pool checks a connection before use (`pool_pre_ping`), so it recovered on its next request. The agent's psycopg pool didn't, and kept handing out closed connections, so one claim failed twice before it was decided. The pool now checks each connection before handing it out (`check=ConnectionPool.check_connection`).
  - The claims worked in a queue run were traced without their session. Langfuse's handler reads `langfuse_session_id` from the metadata only when the graph is the outermost run, and in a queue run it runs inside the queue agent's tool call. The session is now set with Langfuse's `propagate_attributes` around the claim's stream, which puts it on every span, so it holds in a run, on its own and after a sign-off. A test runs a claim inside another run and checks that the session is set.
- Added during the build, from the second trial run: a sign-off took 4.2 to 5.7 seconds to show as paid, against the brief's five. The payment was saved about 3.3 seconds after the click, and the dashboard showed it at its next refresh, every 2 seconds. I timed each step of the pick-up and made four changes:
  - The dashboard refreshes every second.
  - The checkpointer's tables are set up once per process, not on every graph build. A pick-up used to set them up three times.
  - `work` reads the claim and its saved state once, and carries on from that (`resume`). It used to read both twice.
  - The agent's service opens its pool and sets up the tables when it starts, if `DATABASE_URL` is set, so the first pick-up isn't a cold one.

  After them, a sign-off showed as paid in 3.3 seconds, and in 4.5 for the first pick-up after the service reloaded. The pool's connection check adds about 0.1 seconds to each step of the checkpointer, and I kept it.

**Success criteria**

- [x] The live trial on the default model. After `npm run reset` on Supabase, with `npm run dev` running, the queue open in the browser with the Playwright MCP server, and no notebook connected:
  - [x] `npm run agent -- --cap 5` works five claims, printing five lines and a summary. The other 20 stay waiting. (The second trial: CLM-1001 paid $420.00, CLM-1008 and CLM-1011 waiting for sign-off at $2,240.00 and $1,150.00, CLM-1018 referred and CLM-1010 declined. In the first, Supabase closed every connection partway through, and CLM-1010 failed twice before it was declined, which led to the pool's check.)
  - [x] When the run ends, no claim is left in progress. Each claim it worked is decided, waiting for sign-off or left for a handler.
  - [x] While the run goes, the Supabase MCP server shows no more than 12 connections in `pg_stat_activity` whose user is postgres. I check it several times during the run. (Seven checks in the first trial, all 9 connections, 8 of them ours. Six in the second, all 7, 6 of them ours.)
  - [x] A claim over the limit waits for a sign-off. Signed off on the dashboard, it shows as paid within five seconds, with the handler and the time. (In the second trial it took 5.65 and 5.37 seconds, so I made the changes above. I checked them after a reseed, with CLM-1003 and CLM-1008 decided on their own: 4.46 seconds for the first pick-up after the service reloaded and 3.31 for the next, timed in the page from the click to the payment showing.)
  - [x] Through Langfuse's API, that claim's session has traces from before and after the sign-off. (CLM-1008 and CLM-1011: the trace from inside the run, with 7 and 6 model calls, and the trace of the payment after the sign-off, with none.)
  - [x] No claim is paid over $1,000 without a sign-off: a query through the Supabase MCP server for a payment over $1,000.00 with no sign-off returns nothing.
- [x] `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md` and `docs/STATUS.md` describe the product as it now is.
- [x] `npm run check` passes with `.env` moved aside, and I put it back afterwards. Then I report the results. (135 Python tests at 98% coverage, 31 dashboard tests at 100% of statements, and 5 end-to-end tests.)

## Not in this plan

- Rejecting a held payout. A handler can only sign off for now, as the brief says.
- Putting the queue agent on a graph or saving its progress. The brief keeps it on `create_agent`, and a stopped run is closed by the next one.
- Starting runs from the dashboard or the agent's service. Runs still start from the command line.
- The agent's service looking for stopped claims when it starts. Runs do that.
- Working claims in parallel, and scoring the agent against `data/evals/`, which stays closed.
- Sign-in, real payments and messages to customers.

## Choices for you to review

1. **An approval stays in progress until it's paid.** Today an approval within the limit is decided at once and paid a moment later. Keeping it in progress until the `pay` step means "in progress" always says the agent has work left, so a run stopped between a decision and its payment is carried on by the same rule as any other. The claim is shown as In progress for a few seconds longer. The alternative is to keep it decided and look for unpaid approvals separately when a run starts.
2. **The payment comes once the agent has finished.** The brief says to pay straight after the decision. In the graph, the agent's last reply (its one-sentence summary) comes between `decide_claim` and `pay`, as in the lab, where `decide` runs only when the model is done. That keeps one way out of the agent's loop. The alternative is to go to `check` straight after a `decide_claim` and skip the summary.
3. **Carried-on claims don't count against the cap.** They belong to an earlier run, and most just need paying, with no model calls. A run capped at five works five new claims after them. The alternative is to count them, so a run never works more than its cap in all.
4. **A stopped run is closed as "stopped", not "finished".** The brief says the next run finishes it. I record it as stopped, with a summary saying the next run carried on with its claims, so the dashboard doesn't call a run finished when it was cut off.
5. **Tool errors fail the claim after their retries.** Today, once the retries run out, the error goes to the model. With LangGraph's `RetryPolicy`, the claim fails and goes back in the queue. A backend that fails three times in a row is usually down, and a fresh start is the safer answer. The backend's refusals still go to the model.
6. **The agent needs Supabase.** Outside the tests there's no in-memory fallback, because a claim paused by a run has to be picked up by the agent's service, which is another process. The backend still runs on SQLite without `DATABASE_URL`, for the tests.
7. **`npm run reset` clears the agent's saved progress too.** It drops the whole `undercover` schema, the checkpoints included, so you start from scratch each time.
8. **`uv run -m agent` needs `--env-file .env`.** Only npm passes `.env`, so the tests can never pick it up. `npm run agent` does this for you.
9. **Spending on the model.** Your `.env` doesn't set `MODEL_NAME`, so live runs use DeepSeek V4.1 Flash, which costs very little. The live checks work about nine claims in all: one in phase 2, two in phase 4, one in phase 5 and five in phase 6, each after a reseed. Every test uses stub models.
