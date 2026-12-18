# Plan: a swarm of claim agents and a scoreboard

`docs/SWARM.md` asks for three things: a faster way through a busy queue, a clear view of what each claim costs and how long it takes, and a way to measure how often the agent agrees with our handlers. This plan first moves the agent to GPT-6 Luna and records the cost and time of every claim. Then it replaces the queue agent with a dispatcher that has no model and works up to N claims at once, each on its own thread as today. Next comes starting a dispatch from the dashboard, then evaluations on copies of our labelled claims, and last a Scoreboard page that shows the measures from our team's labs. The live runs and the documents come at the end.

> **Sidenote from the brief:** For consistency with the course, please read `labs/week2day4.ipynb` and build the dispatcher in the same style as the lab. Where the lab and this brief differ, follow the brief.

I've read the lab, and the dispatcher follows its shape. It's a `StateGraph` with no model, a `list_claims` node, a `fan_out` edge that returns one `Send` per claim, a `work_claim` node with a `RetryPolicy`, an `operator.add` reducer that collects what comes back, and `max_concurrency` in the config to cap the swarm. The scores are the lab's `is_right`, `mistake_cost` and `run_scores`, with the same $1,500 and $50 figures. Where the brief asks for something different, I follow the brief. The table under "Where the lab and the brief differ" lists each case.

**One dependency change: LangGraph from 1.2.12 to 1.3.4.** The brief asks for a worker with an `error_handler`. I tried this in a scratch graph. In 1.2.12 the handler runs and the dispatch reaches its last node, but then `invoke` raises the error the handler already dealt with. That's a bug: the executor ignores LangGraph's own list of handled errors. 1.3.4 fixes it. On 1.3.4 the same scratch graph retried the rate-limited claim 3 times, sent another error straight to the handler, ran `finish` once, never ran more than 3 claims at once, and raised nothing. LangGraph comes in through LangChain today, so I add `langgraph>=1.3.4` to `pyproject.toml`. Nothing else is added. (When building: LangChain 1.4.2 requires LangGraph below 1.3, so the upgrade also brings LangChain 1.7.0 and langchain-core 1.9.5, with LangSmith and certifi. That's the smallest change uv could resolve, and every check passes on it.)

## How it fits together

```
dashboard ──/api──▶ backend ──backend/agent_service.py──▶ the agent's service (port 8002)
 queue: start a         │       N, and the set for an         answers at once, or 409 while
 dispatch, run panel    │       evaluation                    a dispatch or evaluation runs
 scoreboard: start an   │                                                │ in the background
 evaluation, measures   │                                                ▼
                        │                                   the dispatcher (LangGraph, no model)
                        │                                   list_claims ══Send══▶ work_claim ──▶ finish
                        │                                   at most N at once        │ main.work(claim_id, run_id)
                        │                                                            ▼
                        │◀──/api: claims, runs, model calls, work times──── the claim graph, as today:
                        │                                                   one thread per claim, a saver of
                        ▼                                                   its own, traced in Langfuse with
         Supabase, schema "undercover": claims and evaluation copies,       the run's id as a tag
         runs, run_claims, model_calls, work_times, held_out_claims,
         handler_decisions, and LangGraph's checkpoints
```

The main choices, and why:

1. **Code picks the claims, not a model.** The queue agent spent model calls deciding something a rule decides: every claim in progress and every waiting claim, oldest submitted first. The dispatcher applies that rule in Python, works the claims with up to N claim agents at once, and costs nothing beyond the claims themselves.
2. **Each claim keeps its own thread.** The dispatcher starts claims and saves nothing of its own. A claim waiting days for a sign-off pauses only its own graph, and a restart is recovered claim by claim, as today. I checked that a claim graph streamed inside a dispatcher node saves its checkpoints on its own thread, where the agent's service finds them later, and that its `interrupt()` stays inside the claim.
3. **One function is the door to the claim agent.** The worker calls `main.work(claim_id, run_id)` and nothing else in the claim agent. It carries on a claim in progress or starts a waiting one, as it does today. Later we can point that one function at the agent in the cloud.
4. **Three layers put problems right, smallest first.** The claim graph's `agent` node still retries a model call 3 times. If a rate limit or timeout outlasts that, `work` lets the error through without settling the claim. The worker's `RetryPolicy` then waits and calls `work` again, which carries on from the last saved step as the same attempt. When those retries run out, the worker's `error_handler` leaves the claim in progress for the next dispatch. Any other error is settled by `work`, as today: the claim is released, and the worker tries it once more. The backend still refuses a second decision or payment, which makes every retry safe.
5. **The records do the reporting.** Each model call's tokens and cost, and each stretch of work on a claim, are recorded in the backend with their run. The run panel, its summary and the scoreboard are all built from those records when they're read, so no model writes them and they can't drift from what happened.
6. **Evaluations work copies, not the queue.** An evaluation copies each claim of its set into the claims table under a new id, marked with the evaluation's id. The queue, the dispatch and sign-offs all ignore copies. The claim agent works a copy exactly as it works a real claim, which is the point of the test.
7. **The answer key stays in the backend.** Seeding stores the held-out claims and the handlers' decisions in tables of their own. Only the evaluation code reads them: to copy the held-out claims, to pick the five `tiny` claims, and to score. No claim operation reads them, and the agent's service never asks for them.
8. **The service runs the swarm.** The dashboard asks the backend, the backend asks the service, and the service answers at once and works in the background. Only one dispatch or evaluation runs at a time, because the service holds a lock while it runs.

### The dispatcher

```
                    one Send per claim, at most N at once
START ──▶ list_claims ════════════════════════════════▶ work_claim ──▶ finish ──▶ END
              │                                          retry on a rate limit or timeout:
              └──── no claims to work ──────────────▶ finish     3 tries, after about 10 and 20 seconds
                                                         error_handler: leave the claim in progress
```

| Part | What it does |
|---|---|
| `Dispatch` (the state) | The run's id, N, the set and `tiny` for an evaluation (no set for a dispatch), the claims to work, and `lines`, each claim's one line, collected with `operator.add` as in the lab |
| `list_claims` | For a dispatch: reads the queue from the backend and keeps the claims in progress and waiting, oldest submitted first. It leaves out any claim this process is already working, such as one the service is picking up after a sign-off. Then it records the dispatch and its claims (`create_dispatch`). For an evaluation: asks the backend to make the copies (`create_evaluation`) and gets back their ids, never the handlers' decisions. |
| `fan_out` | One `Send("work_claim", {"claim_id", "run_id"})` per claim, or straight to `finish` when there's none |
| `work_claim` | Calls `main.work(claim_id, run_id)`. If the claim came back to the queue after its first failure, it calls it once more. It prints and returns the claim's line. |
| its `error_handler` | When the rate-limit and timeout retries run out, the claim stays in progress with its saved progress, and its line says the next dispatch carries it on. The dispatch goes on. |
| `finish` | Marks the run finished. LangGraph runs it once, after every worker. |

`dispatch(run_id, n)` and `evaluate(run_id, n, claim_set, tiny)` invoke the graph with `{"max_concurrency": n}`. If the dispatcher itself fails, for example because the backend is down when it lists the claims, the run is marked stopped and the error raised. That's the one place it catches an error.

The harness in `agent/main.py` changes in four small ways:

- `work(claim_id, run_id)` lets `ModelRateLimitError` and `ModelTimeoutError` through without releasing the claim. Every other error is settled as today.
- `work` keeps a set of the claims this process is working, so a claim is never worked twice at once in one process. A second call returns at once with a line saying so.
- Each claim run gets a `PostgresSaver` of its own on the process's shared pool. The checkpointer's tables are still set up once per process. One saver shared by 25 claim agents would make them take turns for its lock.
- The pool waits up to 2 minutes for a free connection, up from psycopg's 30 seconds, so a busy moment makes a claim wait, not fail. It still has at most 4 connections.

### Where the lab and the brief differ

| The lab | This build, following the brief |
|---|---|
| The whole swarm runs on one thread, and LangGraph collects every result in the dispatcher's state | Each claim keeps its own thread and saves its own progress. The dispatcher saves nothing and collects only each claim's one line. The next dispatch finishes what a stopped one left. |
| `list_claims` reads the claims from files | It reads the queue through the backend, or asks the backend to make an evaluation's copies |
| `RetryPolicy(max_attempts=3)` on any error works the whole claim again from the start | The worker retries only `ModelRateLimitError` and `ModelTimeoutError`, carrying on from the last saved step as the same attempt. An `error_handler` leaves the claim in progress when the retries run out. Other errors release the claim, and the worker tries it once more. |
| `record_decision` keeps decisions in a dict | The backend's `decide_claim` records them and refuses a second one |
| Cost is summed from the messages after the claim | The claim graph's `agent` node records each call's tokens and `usage.cost` through a backend operation, with its run |
| One Langfuse trace for the whole run, named with `run_name` | Each claim keeps its own session. Every claim's trace is tagged with its run's id, so the whole run can be found together. |
| Scores are worked out in pandas and sent to Langfuse with `create_score` | The backend scores each evaluation from its own records, and the Scoreboard page shows them. Langfuse gets no scores, because the brief doesn't ask for them. |
| `ChatOpenAI` with `max_retries=5` and a 120-second timeout | `max_retries=0` and a 60-second timeout, as today, so every retry happens in the graph, where we can see it |
| The timeline chart shows the claims overlapping | The run panel shows each claim's start time and its time, beside the run's own time |

### When something goes wrong or stops

| What happens | What the agent does |
|---|---|
| A model call fails | The claim graph's `agent` node tries it again, up to 3 times, as today |
| A rate limit or timeout outlasts those retries | `work` lets it through. The worker waits about 10 seconds, then 20, and carries the claim on from its last saved step, as the same attempt. |
| It's still hitting them after the worker's retries | The claim stays in progress with its saved progress. The dispatch goes on, and the next dispatch carries the claim on. |
| A claim fails with any other error before it's decided | `work` releases it: back to the queue after its first attempt, and the same dispatch tries it once more on a new thread. After its second attempt it's left for a handler. |
| The service is stopped partway through a dispatch | Every claim keeps its saved progress. When the service starts again it marks the dispatch stopped, and the next dispatch carries its claims on as the same attempts. |
| A handler signs off while a dispatch runs | The service picks the claim up, as today. A dispatch that starts meanwhile leaves that claim out. |
| A handler signs off while the service is down | The sign-off stands, and the next dispatch carries the claim on and pays it |
| A step runs again after a restart | The backend treats a repeat start, decision or payment as done, as today |
| A copy in an evaluation is approved over the limit | It's held for sign-off and counts as finished. Its saved progress is cleared, and nobody can sign it off. |

### Our records

| Table | What it holds |
|---|---|
| `runs` (reworked) | Each dispatch and evaluation: its id, a number, kind (`dispatch` or `evaluation`), status (`running`, `finished` or `stopped`), N, the model, the reasoning effort (`low` or `none`), the set and `tiny` for an evaluation, and when it started and finished. The to-do list, cap and summary columns go. |
| `run_claims` (new) | Each run's claims in order. For an evaluation, also the claim each copy came from. |
| `model_calls` (new) | Every model call: the claim, the run (or none), the thread, input and output tokens, and the cost |
| `work_times` (new) | Each stretch of work on a claim: the claim, the run (or none), the thread, and when it started and finished |
| `claims` (one new column) | `evaluation_id`: empty for the queue's claims, the evaluation's id for a copy |
| `held_out_claims` (new) | The 25 held-out claims, out of the queue |
| `handler_decisions` (new) | The handlers' decisions on both sets: the set, claim, decision, payout, reason and whether it's `tiny` |

A stretch of work begins when the harness starts streaming a claim's graph. It ends when the stream ends, whether the claim finished, failed, or stopped to wait for a sign-off. So a wait for a handler is never counted. The work after a sign-off is a new stretch, with its own run or none.

The schema changes, so the dev database is reset during the build with `npm run reset`. Before the live runs it's reset once more, as the brief asks.

### The API

The rules stay the same: an `operation_id`, a one-line docstring, no optional inputs, 404 for an unknown id, 422 for invalid input, and 409 with a plain message for an operation the state doesn't allow. Where an input can be "no run", it's a required field that may be null. Run ids read `dispatch-1a2b3c4d` or `evaluation-1a2b3c4d`, which reads well as a Langfuse tag. A copy's id is its claim's id and the evaluation's number, such as `CLM-1001-E3`.

New in the backend:

| Operation | Method and path | Input | Used by |
|---|---|---|---|
| `record_model_call` | `POST /api/claims/{claim_id}/model-calls` | `run_id` (or null), `thread_id`, `input_tokens`, `output_tokens`, `cost` | The claim graph's `agent` node |
| `record_work_time` | `POST /api/claims/{claim_id}/work-times` | `run_id` (or null), `thread_id`, `started_at`, `finished_at` | The harness |
| `create_dispatch` | `POST /api/dispatches` | `run_id`, `max_concurrency`, `model`, `reasoning_effort`, `claim_ids` | The dispatcher |
| `start_dispatch` | `POST /api/dispatches/start` | `max_concurrency` (1 to 25) | Dashboard |
| `get_latest_dispatch` | `GET /api/dispatches/latest` | | Dashboard |
| `create_evaluation` | `POST /api/evaluations` | `run_id`, `max_concurrency`, `model`, `reasoning_effort`, `claim_set` (`evaluation` or `held_out`), `tiny` | The dispatcher |
| `start_evaluation` | `POST /api/evaluations/start` | `max_concurrency`, `claim_set`, `tiny` | Dashboard |
| `list_evaluations` | `GET /api/evaluations` | | Dashboard |
| `get_evaluation` | `GET /api/evaluations/{run_id}` | | Dashboard |
| `finish_run` | `POST /api/runs/{run_id}/finish` | `status` | The dispatcher |
| `stop_running_runs` | `POST /api/runs/stop-running` | | The agent's service, when it starts |

- `get_latest_dispatch` returns null before the first dispatch. Otherwise it returns the dispatch with each of its claims: state, decision, payout, when this dispatch started it, its time and its model cost in this dispatch. It also returns the dispatch's totals, and once the dispatch has ended, its summary: how many claims were approved, declined and referred, each payout waiting for a sign-off, and each claim left for a handler or still in progress.
- `start_dispatch` and `start_evaluation` write nothing. They pass the request to the agent's service through `backend/agent_service.py` and return its answer: 202 with the run's id, or the service's 409. If the service can't be reached, they answer 503: "The agent's service isn't running, so the dispatch can't start. Start it with npm run dev."
- `get_evaluation` is the only operation that returns the handlers' decisions, for the Scoreboard. The agent has no tool for it, and its service never calls it.

Changed in the backend: `finish_run` takes only a status, because the summary is built from the records. `get_instructions` returns only the claim agent's instructions. `list_claims` leaves out copies. `get_claim` includes `evaluation_id`. `sign_off_claim` refuses a copy. `pay_claim` and the rest stay as they are. Gone: `start_run`, `update_todos` and `get_latest_run`.

The agent's service, at `UNDERCOVER_AGENT` or `http://127.0.0.1:8002`:

| Operation | Method and path | Input | Used by |
|---|---|---|---|
| `health` | `GET /health` | | Checking the service is up |
| `pick_up_claim` | `POST /claims/{claim_id}/pick-up` | | Backend, after a sign-off |
| `start_dispatch` (new) | `POST /dispatches` | `max_concurrency` | Backend |
| `start_evaluation` (new) | `POST /evaluations` | `max_concurrency`, `claim_set`, `tiny` | Backend |

The two starts answer 202 with the run's id at once, or 409 while a dispatch or evaluation runs, saying which. They work in the background.

### Connections to Supabase

| Process | Connects through | At most |
|---|---|---|
| The backend | SQLAlchemy's pool, which waits up to 2 minutes for a free connection, up from 30 seconds | 4 |
| The agent's service: every claim agent of a dispatch or evaluation, and pick-ups | One psycopg pool for the process, which waits up to 2 minutes | 4 |
| `npm run agent -- CLM-1001`, only while it runs | Its own pool | 4 |
| In all during a dispatch | | 8 |

### Names in the brief and in our build

The brief was written against a build that differs from ours in a few names. I follow its intent:

- `npm run seed` is our `npm run reset`. It drops the `undercover` schema with everything in it, so it empties the scoreboard and takes the old to-do list with it. (Our to-do list was a column of `runs`, not a table of its own.)
- The brief puts the dispatcher "beside the four in `docs/CODE_STANDARDS.md`" and asks to update its rules 10 and 13. Our `CODE_STANDARDS.md` has six rules, and none of them is about the agent's parts or the five-claim cap. As in the last build, I describe the agent's parts in `docs/TECH_STACK.md`. I put the rule for live runs in `docs/PROCESS.md`, and leave `CODE_STANDARDS.md` as it is.
- Our end-to-end test of a run is `e2e/todos.spec.ts`. It's replaced by `e2e/run.spec.ts`, which plays out a dispatch through the API.

## Phase 1: GPT-6 Luna, and the cost and time of every claim

**What it builds**

- The model: `openai/gpt-6-luna` with low reasoning effort by default. `MODEL_NAME` still chooses another model, which runs with no reasoning effort set. `main.model_settings()` returns the model's name and its effort, `low` or `none`, for the runs to record.
- The backend: the `model_calls` and `work_times` tables, and the operations `record_model_call` and `record_work_time`.
- The claim graph: `ClaimContext` gains the run's id, or none. The `agent` node reads the reply's input and output tokens and OpenRouter's `usage.cost`, as the lab does, and records them through `record_model_call`. They count as zero when a reply reports none, as our stub models don't.
- The harness: `work`, `run` and `carry_on` take the run's id. `stream` times itself and records the stretch through `record_work_time` when it ends, whatever the outcome. Until phase 2 removes it, the queue agent passes its run's id. The command line and the service's pick-ups pass none.

**Why this way**: Recording in the `agent` node puts the cost next to the call that made it, as the brief asks. The run's id travels in the graph's context, not its saved state. So a claim stopped in one dispatch and carried on in the next charges each dispatch with its own work.

**Success criteria**

- [x] `uv run pytest backend` passes, with tests that:
  - [x] a model call is recorded with its run, and with no run, with its tokens and cost
  - [x] a work time is recorded with its run and its seconds worked out from the start and finish
  - [x] an unknown claim returns 404, and negative tokens or cost return 422
  - [x] the API rules hold, including the `run_id` that's required but may be null
- [x] `uv run pytest agent` passes on stub models:
  - [x] The default model is `openai/gpt-6-luna` with low reasoning effort. With `MODEL_NAME` set, the effort is unset and the settings say `none`.
  - [x] Each model call's tokens and cost, from stub replies that carry them, are recorded with the claim's run, one record per call.
  - [x] Cost and time are recorded with their run and leave out a wait for a sign-off. On a fake clock, a claim approved for $1,250.00 in run R stops at `sign_off` and records one stretch with R. The pick-up after the sign-off records a second stretch with no run. Neither covers the time between the stop and the sign-off.
  - [x] Failed attempts are counted. A claim whose model fails after two calls, and which is released, still has its two calls and its stretch recorded with its run.
- [x] With the dev backend running, `curl` posts a model call and a work time for CLM-1001 and gets each back. Then `npm run reset`.
- [x] `npm run check` passes.

## Phase 2: The dispatcher in place of the queue agent

**What it builds**

- LangGraph 1.3.4, in `pyproject.toml` and `uv.lock`.
- The backend: `runs` reworked and `run_claims` added. `create_dispatch`, `finish_run`, `stop_running_runs` and `get_latest_dispatch` work as described under "The API", with the claims, totals and summary built from the records. `get_instructions` returns only the claim agent's instructions.
- `agent/dispatcher.py`: the graph above, with `dispatch(run_id, n)`. The worker's `RetryPolicy` retries on LangChain's `ModelRateLimitError` and `ModelTimeoutError`. Its `error_handler` leaves the claim in progress.
- The harness changes listed under "The dispatcher": the errors `work` lets through, the set of claims being worked, a saver for each claim run, and the pool's longer wait.
- Langfuse: each claim's trace is tagged with its run's id, with `langfuse_tags` in the run's metadata, as the brief asks. Langfuse reads that metadata only when the claim's graph is the outermost run, and inside the dispatcher it isn't. That's the same reason the session is set with `propagate_attributes` today, so the tag goes there too.
- The agent's service: `start_dispatch` answers 202 with the run's id, or 409 while a run is going, and runs the dispatch in the background. When the service starts, a background thread waits for the backend for up to 30 seconds, then marks any dispatch or evaluation still running as stopped. The thread is there so the service starts at once even while the backend is starting.
- What goes: `agent/queue_agent.py` with its middleware, `backend/instructions/queue.md`, `write_todos` and the to-do list, the queue page's to-do panel with its tests, `e2e/todos.spec.ts`, and `npm run agent` without a claim id. `npm run agent -- CLM-1001` still works one claim, and with no claim it says to name one. The instructions page shows the claim agent's instructions.

**Why this way**: Retrying the whole worker on a rate limit is safe only because `work` carries a claim on from its last saved step and the backend never decides or pays twice. Any other error is left to `work`, which already knows how to release a claim. The two kinds of failure stay apart, and neither stops the dispatch.

**Success criteria**

- [x] `uv run pytest backend` passes, with tests that:
  - [x] `create_dispatch` records the run and its claims in order, and a repeated run id returns 409
  - [x] `finish_run` ends a running run and refuses one that has ended. `stop_running_runs` stops every running run and leaves the rest.
  - [x] `get_latest_dispatch` is null before the first, and returns each claim with its state, cost and time in this dispatch only
  - [x] the summary is built from the records: approved, declined and referred counts, each payout waiting for sign-off, and each claim left for a handler or still in progress
  - [x] `get_instructions` returns only "Working a claim"
- [x] `uv run pytest agent` passes on stub models:
  - [x] Never more than N claims are worked at once. Ten claims at N=3, with `main.work` replaced by a stand-in that counts the claims running at once, never pass 3, and all ten finish.
  - [x] A dispatch works every claim in progress and every waiting claim, oldest submitted first. It leaves out decided claims, claims left for a handler, and a claim this process is already working.
  - [x] A claim that hits a rate limit carries on as the same attempt with one decision. Its model raises `ModelRateLimitError` through the `agent` node's retries, then decides. The claim keeps 1 attempt and its thread, and the steps before the error aren't recorded twice.
  - [x] A claim that keeps hitting the rate limit stays in progress when the retries run out, with 1 attempt and its saved progress. The dispatch doesn't stop: the other claims are decided and the run is finished.
  - [x] A claim that fails goes back and is tried once more in the same dispatch: it fails, then is decided, with 2 attempts. One that fails both times is left for a handler, and the dispatch goes on.
  - [x] A second start is refused. While a dispatch runs on a stub that waits, a second `POST /dispatches` returns 409, and the first finishes.
  - [x] When the service starts, a dispatch left running is marked stopped.
  - [x] A claim stopped partway in one dispatch is carried on by the next, on the same thread and as the same attempt.
  - [x] Cost and time are recorded with the dispatch's run.
  - [x] A claim worked by the dispatcher has its run's id in `langfuse_tags` and in `propagate_attributes`, and keeps its session.
  - [x] Each claim run gets a saver of its own, and the pool waits 2 minutes for a connection.
  - [x] `npm run agent -- CLM-1001` works one claim. With no claim it exits with a message to name one.
  - [x] The service's operations follow the API rules.
- [x] `e2e/instructions.spec.ts` sees "Working a claim" and no "Running the queue". The other end-to-end tests pass.
- [x] A live check with no model. After `npm run reset`, with `npm run dev` running, I record a dispatch with no claims through the backend with `curl`. Then I restart `npm run dev`, and `GET /api/dispatches/latest` shows it stopped.
- [x] `npm run check` passes.

## Phase 3: Starting a dispatch from the dashboard

**What it builds**

- `backend/agent_service.py`: the backend's client for the agent's service. The pick-up after a sign-off moves here from `backend/main.py`, beside `start_dispatch(n)`.
- The backend's `start_dispatch` operation, as described under "The API".
- The queue page, in place of the to-do list:
  - A "Dispatch" panel. A handler chooses "Claim agents at once", from 1 to 25 with 3 to start with, and presses "Start dispatch". A refusal or a service that isn't running shows as an alert with the backend's message.
  - The run panel for the latest dispatch: whether it's running, finished or stopped, when it started, N, its model cost, its time and its agents' time added up. Below that, each of its claims with its state, decision, payout, start time, time and model cost, each claim linked to its page. When the dispatch ends, the panel shows the summary built from the records. It refreshes every second with the rest of the page.
- The end-to-end tests: the stand-in for the agent's service accepts `POST /dispatches`, records what it was sent, and lists it at `/starts`. `e2e/run.spec.ts` replaces `e2e/todos.spec.ts`.

**Why this way**: The backend asks the service and writes nothing first, as the brief asks, so the service is the one place that decides whether a run can start. The dashboard never talks to the service, so a handler's browser needs only the backend.

**Success criteria**

- [ ] `uv run pytest backend` passes, with tests that:
  - [ ] a start reaches a stand-in for the service with N, returns its run id, and writes no run of its own
  - [ ] the service's 409 comes back as a 409 with its message
  - [ ] with the service unreachable, the start answers 503 and says the service isn't running
  - [ ] N of 0 or 26 returns 422 and reaches nothing
  - [ ] the pick-up after a sign-off still works from `backend/agent_service.py`
- [ ] Vitest passes for the start form (3 to start with, 1 to 25, the N it sends, the refusal, the service that isn't running) and for the run panel (running, finished with its summary, stopped, the cost and the times). Dashboard coverage stays at least 80%.
- [ ] `e2e/run.spec.ts` passes:
  - [ ] Choosing 7 and pressing "Start dispatch" reaches the stand-in on port 8003 with `max_concurrency` 7.
  - [ ] A dispatch played out through the API, with two claims, their decisions, model calls and work times, shows each claim and its state in the panel without a reload. When it finishes, the panel shows the summary, the model cost and the time.
- [ ] `npm run e2e` passes twice in a row.
- [ ] In the browser with the Playwright MCP server, with a dispatch made through the dev backend's API and no model:
  - [ ] The panel has no horizontal scroll at 1280 pixels wide and at 390.
  - [ ] I take a screenshot in light mode and one in dark mode, and check them against `docs/BRAND.md`.
  - [ ] With only the backend and the dashboard running, pressing "Start dispatch" says the agent's service isn't running. Then `npm run reset`.
- [ ] `npm run check` passes.

## Phase 4: Evaluations

**What it builds**

- Seeding: `held_out_claims` and `handler_decisions` from `data/evals/`, read only by `backend/db.py`. `npm run reset` also reports the held-out claims and the decisions it seeded.
- The claims table's `evaluation_id`. `list_claims` leaves out copies, so they never show in the queue and a dispatch never lists them. `sign_off_claim` refuses a copy: "CLM-1002-E3 is a copy in an evaluation, so nobody can sign it off."
- `runs` gains the set and `tiny`. `create_evaluation` copies each claim of the set, or just its five `tiny` claims. The queue's 25 are copied from their seeded records, so a copy starts as the claim first arrived, whatever the queue has done since. The held-out set is copied from `held_out_claims`. Each copy gets a new id, written into its record too, and starts waiting with no attempts. The response lists only the copies' ids.
- The dispatcher's evaluation branch, and `evaluate(run_id, n, claim_set, tiny)`. When a copy ends held for sign-off, `work` clears its saved progress with the checkpointer's `delete_thread`, and the copy counts as finished.
- The agent's service gains `start_evaluation`, under the same lock as a dispatch. The backend gains `start_evaluation`, which passes N, the set and `tiny` through `backend/agent_service.py`.
- The answer-key tests change with the rule. Today a test fails if the backend mentions `evals` at all. From now on, only `backend/db.py` may read `data/evals/`, and only the evaluation code may read the two answer-key tables. The agent's code still never mentions `data/` or `evals`.

**Why this way**: Copies in the claims table go through exactly the operations a real claim does: start, decide, pay and steps. So an evaluation measures the agent we run, not a version of it. Marking them, rather than keeping them in a table of their own, keeps the claim agent and its tools as they are.

**Success criteria**

- [ ] `uv run pytest backend` passes, with tests that:
  - [ ] seeding stores 25 held-out claims and 50 decisions, ten of them `tiny`, and the queue still has its 25 claims
  - [ ] an evaluation of the evaluation set makes 25 copies, its `tiny` version 5, and the held-out set's `tiny` version 5. Each copy's record carries its new id, and it starts waiting.
  - [ ] the queue is left as it was: `list_claims` is the same before and after an evaluation is made and worked through the API
  - [ ] `get_claim` on a copy holds nothing from the handlers' decisions: none of their fields and none of their reasons' text
  - [ ] a sign-off on a copy is refused with 409 and changes nothing
  - [ ] only `backend/db.py` reads `data/evals/`, and no claim operation reads the answer-key tables
- [ ] `uv run pytest agent` passes on stub models:
  - [ ] An evaluation of the five `tiny` claims leaves the queue as it was. Its copies are decided. A copy approved over the limit is held for sign-off, counts as finished, and its saved progress is cleared. The run is finished.
  - [ ] While the evaluation runs, every request the agent makes to the backend is recorded. None of them reads an evaluation, so none asks for the handlers' decisions.
  - [ ] A dispatch after an evaluation works no copies.
  - [ ] A start of either kind is refused while the other runs.
- [ ] Against the dev backend with `curl`, and no model: an evaluation made through the API leaves the queue's counts as they were, and its copies' pages load. Then `npm run reset`.
- [ ] `npm run check` passes.

## Phase 5: The scoreboard

**What it builds**

- `backend/scoring.py`: the lab's measures. `is_right` and `mistake_cost` work as in the lab. A wrongful decline costs $1,500, a wrongful approval its payout whether or not it was paid, a needless referral $50, and a wrong amount on a right approval the difference. A copy the agent didn't decide counts as a referral. Over a run it works out `decision_accuracy`, `accuracy`, the cost of mistakes, the straight-through rate, model cost per claim, time per claim, and the time for the whole run.
- `list_evaluations`, newest first, with each evaluation's set, N, model, reasoning effort, status and measures. `get_evaluation` adds each claim: the claim it copies, the copy's id, the handler's decision and payout, the agent's decision, payout and reason, whether it's right, what the mistake costs, its model cost and its time.
- The dashboard:
  - "Scoreboard" joins the links at the top.
  - The Scoreboard page (`#/scoreboard`): a form to start an evaluation, with the set (the evaluation set or the held-out set), "Only the five tiny claims", and N from 1 to 25 with 3 to start with. Below it is a table of the evaluations, newest first, with every measure. A stopped evaluation is marked Stopped.
  - The evaluation page (`#/scoreboard/<run id>`): the measures, then each claim with the handler's decision and payout beside the agent's. A miss is marked in Raspberry so it's easy to spot. Each claim links to its copy's page.
  - A copy's claim page says it's a copy worked by an evaluation, links back to the evaluation, and has no sign-off form. A copy held for sign-off says it counts as finished and that nothing will be paid.

**Success criteria**

- [ ] `uv run pytest backend` passes, with a test whose measures match ones worked out by hand. It plays out an evaluation of the five `tiny` claims of the evaluation set through the API, with one claim of each kind: a right approval, a right approval with the wrong amount, a wrongful decline, a wrongful approval held for sign-off and unpaid, and a claim left undecided. The test states the expected `decision_accuracy`, `accuracy`, cost of mistakes, straight-through rate, model cost per claim, time per claim and run time as numbers worked out by hand. There are also tests for the newest-first list and for a stopped evaluation.
- [ ] Vitest passes for the Scoreboard page, the evaluation page with a miss marked, and a copy's claim page with no sign-off form. Dashboard coverage stays at least 80%.
- [ ] `e2e/scoreboard.spec.ts` passes:
  - [ ] Starting an evaluation of the held-out set's `tiny` claims with N=5 reaches the stand-in with `max_concurrency` 5, `claim_set` `held_out` and `tiny` true.
  - [ ] An evaluation the test plays out through the API, as `e2e/run.spec.ts` does with a dispatch, appears on the scoreboard with every measure. It opens to its claims, with the handler's decision beside the agent's and the miss marked, and a claim's link opens its copy's page with no sign-off form.
- [ ] In the browser with the Playwright MCP server, with an evaluation made through the dev backend's API and no model: the Scoreboard and evaluation pages have no horizontal scroll at 1280 and 390 pixels, and I check a light and a dark screenshot against `docs/BRAND.md`. Then `npm run reset`.
- [ ] `npm run check` passes.

## Phase 6: The live runs and the documents

**What it builds**

- The live runs from the brief, after one `npm run reset`, with `npm run dev` running, the default model, no notebook connected, and the dashboard driven through the Playwright MCP server.
- `docs/SPEC.md`: its sections on working the queue and on what the team needs to see describe the product as it now is: dispatches with N claim agents at once, how problems are put right, cost and time, evaluations and the scoreboard. Its Rules stay as they are.
- `docs/TECH_STACK.md`: the agent's parts (the claim agent, the dispatcher, the command line and the agent's service), with the queue agent gone. Also GPT-6 Luna, LangGraph 1.3, a saver for each claim run, the connections, the tags in Langfuse, and the answer key in the backend.
- `docs/PROCESS.md`: the end-to-end stand-in now records starts too. Live runs with the real model start with one reseed and use a dispatch or an evaluation of the five `tiny` claims, in place of the old five-claim cap.
- `docs/STATUS.md`: what's built and how to run it.

**Success criteria**

- [ ] A dispatch stopped partway and carried on:
  - [ ] I start a dispatch at N=3 on the queue page. Partway through, I stop it with `kill -9 $(lsof -ti tcp:8002)`, which kills uvicorn's reloader and its worker, so `npm run dev` stops the others. Then I start `npm run dev` again, and the run panel shows the first dispatch stopped.
  - [ ] A dispatch at N=25 carries on the claims left in progress as the same attempts, with the same threads and attempts. It works the rest with 25 at once, which the claims' start times show.
  - [ ] Its run takes well under the sum of its claims' times.
  - [ ] Comparing claims worked from the start, each takes about as long at N=25 as at N=3. If they're slower, I find where the time goes and report it, keeping to 4 connections: the wait for a connection in each pool, the model's latency in Langfuse, and the backend's response times.
  - [ ] Claims held for sign-off wait. A sign-off on the dashboard shows as paid within five seconds.
  - [ ] No claim fails for want of a database connection: through the Supabase MCP server, no problem step names a pool or connection error.
  - [ ] Checked several times during the dispatch, Supabase shows no more than 12 connections whose user is postgres in `pg_stat_activity`.
  - [ ] Through Langfuse's API, the claims of the N=25 dispatch are found together by its tag.
- [ ] Two evaluations:
  - [ ] An evaluation of the evaluation set at N=25 and one of the held-out set's five `tiny` claims at N=5 appear on the scoreboard with every measure.
  - [ ] The queue page's counts are the same before and after them.
- [ ] `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md` and `docs/STATUS.md` describe the product as it now is. `docs/CODE_STANDARDS.md` stays as it is, as explained under "Names in the brief and in our build".
- [ ] `npm run check` passes with `.env` moved aside, and I put it back afterwards. Then I report the results.

## Not in this plan

- Stopping a running dispatch or evaluation from the dashboard. It runs to the end, or until the service stops.
- Starting dispatches from the command line. `npm run agent -- CLM-1001` works one claim.
- The agent's service carrying on stopped claims when it starts. The next dispatch does that.
- Sending scores to Langfuse, a timeline chart, and comparing two evaluations side by side.
- Rejecting a held payout, sign-in, real payments and messages to customers.

## Choices for you to review

1. **LangGraph 1.3.4.** It fixes the bug that makes a dispatch with an `error_handler` raise after it has finished. The alternative is to stay on 1.2.12 and catch that error ourselves around `invoke`, which hides a library bug in our code. The labs use LangGraph too. 1.3 is a minor version, and I run the checks after the upgrade.
2. **A claim that fails is tried again straight away, by the same worker.** It goes back to the queue, and the worker calls `work` once more, which starts it afresh on a new thread. The alternative is a second round after every other claim, which keeps the dispatch's slots for fresh claims but adds a node and a loop to the graph.
3. **Time is recorded when a stretch of work ends.** A stretch cut off by `kill -9` isn't counted, so the stopped N=3 dispatch shows less time than its claims took. The claim's state still shows it in progress. The alternative is to open a record when the stretch starts and close it at the end. That shows live start times, at the cost of a second operation and records left open by a crash.
4. **Copies live in the claims table, marked with their evaluation, with ids like `CLM-1001-E3`.** The id shows which claim a copy came from and holds nothing from the handlers' decisions. The alternative is a table of their own, which would need a second set of claim operations for the agent.
5. **An approved copy within the limit is paid by the graph's `pay` step,** as any approval is, because nothing about a payment is real. Only an approval over the limit is held, and it can't be signed off.
6. **A stopped evaluation shows its measures, marked Stopped.** The copies it didn't reach count as referrals, by the brief's rule, so its measures read low. The alternative is to show no measures for a stopped evaluation.
7. **The run panel shows the latest dispatch only.** Evaluations are on the Scoreboard. A start of either kind while the other runs is refused with a message saying which one is running.
8. **Both pools wait up to 2 minutes for a connection, up from 30 seconds.** That keeps "wait rather than fail" true in the backend too, which every claim agent goes through. Neither pool grows beyond 4.
9. **The Langfuse tag goes in two places:** `langfuse_tags` in the metadata, as the brief asks, and `propagate_attributes`. Inside the dispatcher the metadata alone isn't read, for the same reason the session isn't.
10. **Spending on the model.** Your `.env` doesn't set `MODEL_NAME`, so the live runs use GPT-6 Luna. Only phase 6 calls it: about 25 claims across the two dispatches, 25 in the evaluation set and 5 held-out claims, about 55 in all. The lab worked about 50 claims on the same model for a few cents. Ours makes more calls per claim, because it reads sections and works out the payout, so expect somewhat more. Every test uses stub models.
