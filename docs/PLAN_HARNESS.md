# Plan: the harness

`docs/HARNESS.md` asks for an agent that organizes its own work. One run works the whole queue, or a capped part of it. The agent plans that work as a to-do list the team can watch, and hands each claim to a fresh subagent. It looks up the claims manual and the policy wording section by section, and it puts its own problems right. This plan builds that into our own `create_agent` agent with LangChain's middleware, adds no new dependencies, and keeps every rule in `docs/SPEC.md`.

## How it fits together

```
npm run agent -- --max 5
        │
        ▼
the queue agent                                     the dashboard
  tools: list_waiting_claims, write_todos,            queue page: the run's to-do list
         work_claim                                   claim page: the steps and what it read
  middleware: retry the model, limit model calls,
              check for missed claims
        │ work_claim("CLM-1020")        ▲ one line back:
        ▼                               │ "CLM-1020: approve, payout $240.00, paid."
the claim agent: a new one for each claim, on its own thread
  tools: get_claim, get_policy, get_claim_history,
         read_section, decide_claim, pay_claim
  middleware: retry the model, retry tools, limit model calls
        │ every step, through the API
        ▼
backend (FastAPI, SQLite): claims, steps, runs and their to-do lists,
                           and the wording and the manual, section by section
```

The main choices, and why:

1. **Two agents, both our own `create_agent`.** The queue agent organizes the work and the claim agent decides one claim. A subagent here is just a tool: `work_claim` builds a new claim agent on a new thread, runs it to the end, and returns one line. The queue agent's context grows by one line per claim, not by a claim's documents and readings, so the twenty-fifth claim costs about what the first did. The brief rules out another agent framework, and this needs none.
2. **The harness is tools and middleware.** LangChain's `create_agent` takes middleware that wraps each model call and tool call. I use three of LangChain's own: `ModelRetryMiddleware`, `ToolRetryMiddleware` and `ModelCallLimitMiddleware`. I write one more, `CheckForMissedClaims`, which runs after each model reply. All four are described below.
3. **Problems are put right in layers, smallest first.**

   | What goes wrong | What handles it | What happens |
   |---|---|---|
   | A model call times out, or the provider returns an error | `ModelRetryMiddleware`, with a 60-second timeout on each call | Tried again up to 3 times, after 2, 4 and 8 seconds. The claim carries on. |
   | A tool call to the backend fails | `ToolRetryMiddleware` | Tried again twice, then the error goes to the model as the tool's result |
   | A claim agent goes round in circles | `ModelCallLimitMiddleware`, 30 model calls | The claim agent stops |
   | A claim agent fails or stops before deciding | `work_claim`, with the backend's `release_claim` | The first time, the claim goes back in the queue. The second time, it is left for a handler. A step on the claim says what went wrong. |
   | The run is stopped partway through a claim | The next run, as it starts | It releases any claim left in progress, by the same rule |
   | The queue agent tries to finish too soon | `CheckForMissedClaims` | It is sent back with the claims it missed |
   | The queue agent goes round in circles | `ModelCallLimitMiddleware`, 5 model calls per claim plus 10 | The run ends, and the claims it didn't reach stay waiting |

   The OpenAI client's own retries are turned off, so all the retrying happens in one place you can see.
4. **The backend still enforces the rules that matter.** No claim is decided or paid twice, because the backend refuses a second decision or payment, as it already does. That also makes every retry safe: if a `decide_claim` times out after the backend has saved it, the retry gets a 409 and changes nothing. The cap on a run is enforced in `work_claim`, not left to the prompt. This is the same idea as the pilot's payment rule.
5. **Looking things up the way a handler does.** The backend splits the wording and the manual at their numbered sections. The claim agent's instructions end with the contents of both: each section's number and title, and the named notes inside it, such as "Wild animals" in section 7 of the manual. The agent reads the sections it needs with `read_section`. A handler knows what's in the manual and opens the right page, and this works the same way. It also keeps the prompt short, because the whole wording is no longer in every prompt. Each section read is recorded as a step of a new kind, `reading`, and the claim page lists these under "What the agent read".
6. **The to-do list belongs to the agent and is stored in the backend.** The queue agent writes and updates the list with its own `write_todos` tool, which replaces the whole list each time, as LangChain's `TodoListMiddleware` does. I don't use that middleware because it has three statuses, not the four the brief asks for, and it keeps the list inside the agent, where the dashboard can't see it. The queue page reads the current run every 2 seconds.
7. **The one-line report comes from the backend's record.** After a claim agent finishes, `work_claim` reads the claim from the backend and reports what was recorded, not what the claim agent said it did. A failing agent can't be relied on to report its own failure, so the harness, not the claim agent, releases a failed claim.
8. **Two sets of instructions, read only.** `backend/instructions/queue.md` is for running the queue and `backend/instructions/claim.md` is for working a claim. `get_instructions` returns both exactly as the agents receive them, and the instructions page shows both. I write them from the policy wording and the claims manual, and I don't open `data/evals/`.

### Claim states

| State | Label | Color | How a claim gets there |
|---|---|---|---|
| `waiting` | Waiting | Cerulean | Seeded, or released after its first failure |
| `in_progress` | In progress | Marigold | A claim agent starts on it |
| `waiting_for_sign_off` | Waiting for sign-off | Coral | Approved with a payout over $1,000 |
| `decided` | Decided | Sea Green | Declined, referred, approved at $1,000 or less, or signed off |
| `left_for_handler` | Left for a handler | Raspberry | Released after its second failure |

The brand adds Raspberry fifth, and it's also the brand's alert color, which suits a claim the agent couldn't finish.

### To-do statuses

| Status | Label | Color |
|---|---|---|
| `to_do` | To do | Cerulean |
| `in_progress` | In progress | Marigold |
| `done` | Done | Sea Green |
| `left_for_handler` | Left for a handler | Raspberry |

### The API

New operations, which follow the same rules as before: an `operation_id`, a one-line docstring, no optional inputs, 404 for an unknown id, 422 for invalid input, and 409 with a plain message for an operation the state doesn't allow.

| Operation | Method and path | Input | Used by |
|---|---|---|---|
| `get_section` | `GET /api/documents/{document}/sections/{section}` | | Claim agent |
| `release_claim` | `POST /api/claims/{claim_id}/release` | `thread_id`, `problem` | `work_claim` |
| `start_run` | `POST /api/runs` | `run_id`, `max_claims` | Queue run |
| `update_todos` | `PUT /api/runs/{run_id}/todos` | `todos`, each with `text` and `status` | Queue agent |
| `finish_run` | `POST /api/runs/{run_id}/finish` | `status` (`finished` or `stopped`), `summary` | Queue run |
| `get_latest_run` | `GET /api/runs/latest` | | Dashboard |

Changed operations:

- `get_instructions` returns a list of instructions, each with a name, a title and the text. It no longer adds the whole policy wording.
- `start_claim` counts the claim's attempts. It is also allowed on a claim left for a handler, so a handler can still run that claim by its id once the problem is fixed.
- `add_step` accepts the `reading` kind. `release_claim` adds steps of a second new kind, `problem`.
- Claims carry an `attempts` count.

The database gains a column and a table, so after this build the dev database is reset once with `npm run reset`. The brief asks for a reseed before any live run anyway.

## Phase 1: Looking things up in the manual and the wording

**What it builds**

- `backend/documents.py`: reads `data/policy_wording.md` and `data/claims_manual.md`, splits each at its numbered `##` headings, and builds the contents. The contents list each section's number and title, and the notes inside it that start with a bold name, such as "7. Interpretation notes: Unattended belongings, Vehicles, Pairs and sets, Wild animals, ...".
- `get_section`: the document is `wording` or `manual`. It returns the document, the section number, a title such as "Claims manual, section 9: Repeat claims", and the text.
- The claim agent's instructions move from `backend/instructions.md` to `backend/instructions/claim.md` and are rewritten from the manual and the wording. They tell the agent to:
  1. work in the manual's order (manual section 4)
  2. read the sections it needs with `read_section`: the wording's section for the benefit, section 1 for the plan's limits, and the manual's sections on documents, the payout and any interpretation note that fits the claim
  3. always check the customer's claim history against the manual's rule on repeat claims (manual section 9)
  4. approve, decline or refer as the manual's section 2 describes, and refer only for the reasons it lists
  5. work out the payout as the wording's section 10 and the manual's section 6 describe
  6. record the decision with reasons in two or three sentences, naming the wording section it relied on, and the manual section too when one settled it
  7. pay a payout of $1,000.00 or less, and leave a larger one for a handler's sign-off

  The contents of both documents follow the instructions. `get_instructions` returns `[{name: "claim", title: "Working a claim", text}]`. The queue agent's instructions join it in phase 3.
- The claim agent gets the tool `read_section(document, section)`, which returns the section's title and text. Each result is recorded as a `reading` step whose first line is the title.
- The model: `deepseek/deepseek-v4.1-flash` with low reasoning effort by default. `MODEL_NAME` still overrides it.
- The claim page gets "What the agent read": the readings in the order they happened, each title opening to the text. The steps list labels readings "Read". The instructions page shows each set of instructions under its own title.
- `docs/SPEC.md`: decisions follow the claims manual as well as the policy wording, and the manual leaves "Not for now". `docs/TECH_STACK.md` gets the new default model, and `docs/STATUS.md` is updated.

**Success criteria**

- [x] `uv run pytest backend` passes, with tests that:
  - [x] the contents list 12 wording sections and 14 manual sections, and the entry for manual section 7 names "Wild animals"
  - [x] `GET /api/documents/wording/sections/5` returns the title "Policy wording, section 5: Baggage and Personal Effects" and text that includes "Belongings left unattended"
  - [x] `GET /api/documents/manual/sections/99` returns 404, and `GET /api/documents/evals/sections/1` returns 422
  - [x] the claim instructions end with the contents of both documents and leave out the sections' text, such as "We start with the eligible amount of each item"
- [x] `uv run pytest agent` passes on a stub model. A scripted run that reads manual section 9 records a `reading` step titled "Claims manual, section 9: Repeat claims", and the tool result the model receives holds the section's text. The system prompt is the claim instructions from `get_instructions`. The default model is `deepseek/deepseek-v4.1-flash`, and `MODEL_NAME` overrides it.
- [x] With the dev backend running, `curl -s localhost:8000/api/documents/manual/sections/7` returns the interpretation notes, including "Wild animals".
- [x] Vitest passes for "What the agent read", the "Read" label and the instructions page's titles. Dashboard coverage stays at least 80%.
- [x] `e2e/claim.spec.ts` adds a reading step through the API and sees it under "What the agent read" without a reload. `e2e/instructions.spec.ts` sees "Working a claim" and the manual's contents, and no input or text area.
- [x] One run with the real model: after `npm run reset`, with the dev backend running, `npm run agent -- CLM-1020` (sunglasses taken by a monkey) finishes. The claim has a decision, reasons and a policy section. In the browser with the Playwright MCP server, its page lists what the agent read, including manual section 7, which holds the note on wild animals. I check the page in light and dark mode.
- [x] `npm run check` passes.

## Phase 2: Putting a failed claim right

**What it builds**

- The backend: claims get an `attempts` count, which `start_claim` adds to, and the new state `left_for_handler`. `release_claim` works only on a claim in progress. After the claim's first attempt it goes back to waiting, and after its second it is left for a handler. Either way, a `problem` step records what went wrong and what happened next, such as "TimeoutError: the model took more than 60 seconds. Back in the queue for another try." or "... It has failed twice and is left for a handler."
- The claim agent's harness in `agent/main.py`:
  - a 60-second timeout on each model call, with the client's own retries off
  - `ModelRetryMiddleware`: 3 retries with backoff, and the error is raised when they run out, so `work_claim` can record it
  - `ToolRetryMiddleware`: 2 retries, then the error goes to the model
  - `ModelCallLimitMiddleware`: at most 30 model calls, after which the claim agent stops rather than raising
- `work(claim_id)`: runs the claim agent on a new thread. If the agent fails, or ends with the claim still in progress, it releases the claim with what went wrong. Catching that error is the one place the harness handles an exception, because one bad claim must never stop the run. It returns one line built from the backend's record:
  - "CLM-1001: approve, payout $420.00, paid."
  - "CLM-1002: approve, payout $1,150.00, waiting for a handler's sign-off."
  - "CLM-1003: refer, payout $0.00."
  - "CLM-1004 failed: TimeoutError: ... Back in the queue for another try."
  - "CLM-1004 failed twice: ... Left for a handler."
  - "CLM-1005: approve, payout $243.00, not paid." This is for the rare claim agent that fails between deciding and paying. The claim is not released, so it is never decided again.
- `npm run agent -- CLM-1001` uses `work` and prints its line.
- The dashboard: a fifth tile and chip, "Left for a handler", in Raspberry. Problem steps are labeled "Problem" and shown as an alert.

**Why this way**: The backend chooses between waiting and left for a handler, so the two-attempt rule holds wherever a release comes from: `work_claim` in this phase, or a new run tidying up in phase 3. The retries in the model and tool middleware put small problems right inside a claim. The claim is released only when they're not enough.

**Success criteria**

- [x] `uv run pytest backend` passes, with tests that:
  - [x] `start_claim` counts attempts
  - [x] releasing after the first attempt moves the claim to waiting with a problem step, and releasing after the second moves it to left for a handler
  - [x] releasing a claim that isn't in progress returns 409 and changes nothing
  - [x] starting a decided claim still returns 409, and starting a claim left for a handler moves it to in progress
- [x] `uv run pytest agent` passes on stub models, with retry delays set to zero so the tests run fast:
  - [x] A model that errors once and then carries on decides the claim in one attempt.
  - [x] A model that keeps erroring leaves the claim waiting, with a problem step naming the error, and `work` reports it back in the queue.
  - [x] Two such runs leave the claim left for a handler, with two problem steps, and `work` says so.
  - [x] A claim agent that finishes without deciding is released the same way.
  - [x] A claim agent stuck calling `get_claim` stops at 30 model calls, and the claim is released.
  - [x] A tool call that raises once is tried again, and the claim is decided.
  - [x] A claim agent that approves $420.00 and then fails before paying leaves the claim decided and unpaid. It is not released, a second `work` on it can't decide it again, and the line says "not paid".
- [x] Against the dev backend with curl: start CLM-1004 and release it, then start and release it again. The claim shows `left_for_handler` with `attempts` 2, and its steps include two problem steps. Then `npm run reset`.
- [x] Vitest passes for the fifth state and problem steps. `e2e/queue.spec.ts` checks that the five tiles add up to 25.
- [x] `npm run check` passes.

## Phase 3: One run works the queue

**What it builds**

- The backend: a `runs` table with the run id, start time, cap, status (`running`, `finished` or `stopped`), to-do list, summary and finish time, and the operations `start_run`, `update_todos`, `finish_run` and `get_latest_run`, which returns null before the first run. `update_todos` and `finish_run` are refused on a run that has finished.
- `agent/queue_agent.py` with `run_queue(max_claims)`, which:
  1. releases any claim left in progress by a run that stopped, by the two-attempt rule
  2. starts the run in the backend
  3. builds the queue agent and runs it. The run's context, which is the run id, the cap and the claims worked so far, is shared by the tools and middleware through `create_agent`'s `context_schema`.
  4. saves the queue agent's final reply as the run's summary. If the queue agent itself fails, the run is saved as stopped with the error, and the error is raised. No claim is left in progress, because `work_claim` releases its own.
- The queue agent's tools:
  - `list_waiting_claims`: the waiting claims in queue order, one line each, with the id, type, submission date, amount claimed and summary
  - `write_todos(todos)`: replaces the run's to-do list in the backend
  - `work_claim(claim_id)`: refuses a claim that isn't waiting, and refuses a new claim once the run has worked its cap, for example "This run is capped at 5 claims and has worked 5, so CLM-1006 stays waiting." Otherwise it calls `work` and returns the line, which it also prints. Trying a claim again doesn't count against the cap a second time.
- `CheckForMissedClaims`: after a model reply with no tool calls, which means the agent is about to finish, it asks the backend for waiting claims. It looks for claims this run worked that are back in the queue and, if the run is under its cap, any other waiting claims. If it finds any, it adds a message naming them and sends the agent back to the model instead of letting it finish.
- `backend/instructions/queue.md`, the instructions for running the queue:
  1. List the waiting claims.
  2. Choose the claims and their order within the cap, starting with the claims that have waited longest.
  3. Write the to-do list: one item per claim, such as "Work CLM-1001: trip delay, $420.00", then "Check for missed claims" and "Write the summary for the handlers".
  4. Work each claim with `work_claim`. When its line comes back, update the list in one go: mark that item done, or left for a handler if the claim failed twice or wasn't paid, and mark the next item in progress. A claim back in the queue stays to do and is tried again after the others.
  5. Before finishing, list the waiting claims again.
  6. Finish with a short summary for the handlers: how many claims were worked, the decisions and payouts, which claims wait for sign-off, and which are left for a handler and why.
  7. Never decide a claim yourself.

  `get_instructions` now returns the queue's instructions, then the claim's.
- The command line:
  - `npm run agent` works the whole queue: a run capped at the number of waiting claims
  - `npm run agent -- --max 5` works at most five claims
  - `npm run agent -- CLM-1001` works one named claim, as in phase 2

  A run prints each claim's line as it goes, then the summary.

**Success criteria**

- [x] `uv run pytest backend` passes, with tests for starting, updating and finishing a run, the latest run (null before any run), 409 on updating a finished run, and 422 on a to-do status that doesn't exist.
- [x] `uv run pytest agent` passes on stub models for the queue agent and the claim agents:
  - [x] The to-do list is stored: after a scripted `write_todos`, `GET /api/runs/latest` returns the items and their statuses.
  - [x] The cap: a run capped at 2 whose agent tries a third claim gets a refusal. The third claim stays waiting with no steps, and exactly two claims leave the queue.
  - [x] A failed claim doesn't stop the run: CLM-1001's claim agent always fails and CLM-1002's decides. The run finishes with a summary, CLM-1001 is left for a handler and CLM-1002 is decided.
  - [x] A failed claim goes back in the queue and is tried again: it fails, then is decided on the second `work_claim`, with 2 attempts, and it counts once against the cap.
  - [x] A claim that fails twice is left for a handler, and a third `work_claim` on it is refused.
  - [x] The check for missed claims: in a run capped at 2, an agent that tries to finish after one claim receives a message naming the waiting claims and carries on. The run ends with two claims worked. In a run that has reached its cap, finishing is not held up.
  - [x] A new run releases a claim left in progress by a run that stopped.
  - [x] A queue agent that fails leaves its run stopped, with the error.
  - [x] The queue agent's system prompt is the queue instructions from `get_instructions`.
  - [x] The command line: `--max 5` runs a queue capped at 5, no arguments runs one capped at the number of waiting claims, and a claim id runs `work` on it.
- [x] `e2e/instructions.spec.ts` sees "Running the queue" and then "Working a claim".
- [x] `npm run check` passes.

There's no live run in this phase. The stub tests cover each behavior, and the one live run of the queue comes in phase 5.

## Phase 4: The to-do list on the dashboard

**What it builds**

- `dashboard/src/api.ts`: `Run` and `Todo` types and `latestRun()`.
- On the queue page, above the claims table, a panel called "The agent's to-do list" for the latest run. It shows whether the run is running, finished or stopped, when it started, its cap ("Up to 5 claims"), how far it has got ("3 of 7 done"), each item with its status, and the summary once the run ends. Before the first run it says "No run yet." It refreshes every 2 seconds with the rest of the page.

**Success criteria**

- [x] Vitest passes for no run yet, each status's label, the progress count, the summary on a finished run and the reason on a stopped run. Dashboard coverage stays at least 80%.
- [x] `e2e/todos.spec.ts` passes. Through the API it starts a run of its own and writes three items, and the page shows them. When it ticks one off, the page shows Done within 3 seconds without a reload. When it finishes the run with a summary, the page shows the summary. It changes no claim.
- [x] In the browser with the Playwright MCP server, with a run and to-do list made through the dev backend's API:
  - [x] At 1280 pixels wide and at 390, the panel has no horizontal scroll.
  - [x] The status chips use the colors in the table above, with the text colors the brand specifies.
  - [x] I take a screenshot in light mode and one in dark mode, check them against `docs/BRAND.md`, and then run `npm run reset`.
- [x] `npm run check` passes.

## Phase 5: A trial run and the documents

**What it builds**

- `docs/SPEC.md` describes the product as it now is: one run works the queue, with an optional cap, the to-do list, the claims manual, and how failures are put right, including the "Left for a handler" state.
- `docs/TECH_STACK.md`: the agent's two entry points, `run_queue(max_claims)` and `run(claim_id, thread_id)`, its LangChain middleware, and the default model.
- `docs/STATUS.md`: what's built and how to run it, including `npm run agent -- --max 5`, resetting the database once after this update, and that one run works at a time.

**Success criteria**

- [x] The live trial on the default model. After `npm run reset`, with `npm run dev` running and the queue open in the browser with the Playwright MCP server, `npm run agent -- --max 5`:
  - [x] shows the to-do list appearing and filling in, with items ticked off as the run goes, without a reload
  - [x] works five claims on its own. The terminal prints five claim lines and a summary, and the other 20 claims stay waiting with no steps.
  - [x] leaves no claim in progress when it ends. Each claim it worked is decided, waiting for sign-off or left for a handler.
  - [x] shows each worked claim's steps and "What the agent read", with at least one section of the wording
  - [x] ends with the run finished and its summary on the queue page
  - [x] makes no payment over $1,000 without a sign-off
  - [x] The trial ran twice, each after a reseed. The first run marked the approvals waiting for sign-off and the referral as left for a handler, and wrote its summary in Markdown. I made the queue instructions clearer on both points, and the second run marked every claim done and wrote plain text.
- [x] `docs/SPEC.md`, `docs/TECH_STACK.md` and `docs/STATUS.md` match the product.
- [x] `npm run check` passes, and I report the results.

## Not in this plan

- Scoring the agent's accuracy against `data/evals/`, which stays closed.
- Starting a run from the dashboard. Runs start from the command line, as in the pilot.
- Working claims in parallel. The brief asks for organized work, not faster work.
- Picking a stopped run up where it left off. A new run takes whatever is still waiting.
- Paying, from the dashboard, a claim that was approved but not paid. It's marked left for a handler on the to-do list and named in the summary.
- The claims manual's letters to customers, sign-in and real payments.

## Choices for you to review

1. **A fifth state, "Left for a handler".** A claim the agent couldn't finish gets its own state, so it isn't mistaken for a decision on its merits. The alternative is to record it as Refer with a note, which keeps four states but mixes "the agent judged this needs a person" with "the agent broke".
2. **The contents in the prompt, the sections on request.** The claim agent always sees what's in each document and opens only what it needs. The alternatives are a search tool, which suits a much longer manual, or a tool that lists the contents, which costs a tool call per claim for the same information.
3. **Our own `write_todos`, not LangChain's `TodoListMiddleware`.** Ours has the brief's four statuses and saves the list where the dashboard can read it.
4. **The cap counts claims, not attempts.** A claim tried a second time doesn't use up another place in a run of five. A run of the whole queue is a run capped at the number of waiting claims, so there's one code path.
5. **Starting a run tidies up.** A new run releases claims left in progress by a run that was stopped, for example with Ctrl+C. That assumes one run at a time, which `docs/STATUS.md` will say.
6. **Oldest first.** The queue instructions ask the agent to start with the claims that have waited longest. It still chooses the order itself, and you may prefer a different rule.
7. **Spending on the model.** Your `.env` doesn't set `MODEL_NAME`, so live runs use DeepSeek V4.1 Flash, which is inexpensive. Only two steps call it: one claim in phase 1 and five claims in phase 5, each after a reseed, as the brief asks. Every test uses stub models.
