# Plan: an improver for the claim agent, and handlers who sign in

`docs/IMPROVE.md` asks for four things. Handlers sign in. The claim agent's configuration is kept in versions. A judge grades each explanation the agent gives. A second agent, the improver, runs the improvement loop from the dashboard: it reads the results, proposes a change, waits for a handler and asks for evaluations, and the backend keeps the change or rolls it back by UnderCover's rule. The dashboard must also look and work like enterprise software. The phases follow the order the brief asks for: sign-in first, so every later page is built signed in, then the configuration's versions and the Settings page, then the judge, then the improver and its page, and last the look of the whole dashboard, the live runs and the documents.

> **Sidenote from the brief:** For consistency with the course, please read `labs/week2day5.ipynb` and build the judge, the configuration's versions and the improver in the same style as the lab. Where the lab and this brief differ, follow the brief.

I've read the lab. The judge is the lab's `judge`: Jev through `openrouter`'s `alpha.decisions.create`, the lab's rubric and its three questions, the score as the grade, and the most likely level as the letter. A configuration has the lab's three levers (instructions, model and reasoning effort), and each change is a new numbered version. The improver is the lab's `create_agent` on Luna at medium effort, with the lab's four tools under the lab's names, `HumanInTheLoopMiddleware` on the two propose tools, and the lab's first recipe. The rule is the lab's `compare` and `keep_or_roll_back`, with the lab's objectives, noise and tolerance. "Where the lab and the brief differ" lists each place I follow the brief.

**One new Python dependency and one new npm dependency:** `pyjwt[crypto]` (`uv add "pyjwt[crypto]"`, as the brief says) and `@supabase/supabase-js` for the dashboard. The `openrouter` package is already installed.

## How it fits together

```
dashboard ── signs in with supabase-js ──▶ Supabase Auth (or the e2e stand-in)
    │ every action sends the access token
    ▼
backend ── checks the token against Auth's JWKS, finds the handler by email
    │  owns: configuration versions, recipe versions, settings, rounds, grades
    │  applies: the approval limit, the spending limit, the keep-or-roll-back rule
    │  calls: Jev (backend/judge.py), as it finishes an evaluation
    │
    └── backend/agent_service.py ──▶ the agent's service (port 8002), one job at a time:
                                       a dispatch, an evaluation, or a stretch of a round
                                         │
                                         ├─ dispatcher ─▶ claim agents built from the run's version
                                         └─ improver (agent/improver.py, HITL, PostgresSaver)
                                              tools through agent/improver_api.py
                                              run_evaluation ─▶ dispatcher, in a fresh contextvars.Context
```

The main choices, and why:

1. **The backend owns everything the improver can't change.** The settings, the evaluation sets, the judge, the rule and the spending limit all live in the backend. The improver's tools can read results and propose. Only a handler's approval, recorded by the service before it resumes the improver, lets a proposal become a version, and only the backend's rule makes a version current.
2. **The held-out set's reasons never leave the backend.** The judge runs in the backend. The improver's view is built there too, and it holds only the held-out scores. The dashboard keeps showing both sets' decisions and payouts as it does today, and no operation returns a held-out reason.
3. **One job at a time, in the service.** The service already runs one dispatch or evaluation at a time. A stretch of a round's work becomes the third kind of job. Its evaluations run inside that stretch, so the rule never refuses them. While a round waits for a handler, nothing is running, so dispatches and evaluations can go ahead.
4. **The service answers a proposal outside the models allowed itself.** `HumanInTheLoopMiddleware` pauses before a propose tool runs. When the service sees a paused proposal with a model or effort that isn't allowed, it resumes at once with a rejection that names the models allowed. The proposal never reaches a handler, and the backend records nothing.
5. **The approval limit is recorded with each decision.** A new limit applies to decisions recorded after it. A claim keeps the limit it was decided under, so changing the limit never releases or holds a payout that is already decided.
6. **A round keeps its own copy of the settings.** When a round starts, it records the settings as they stand. The rule, the spending limit and the number of claim agents in its evaluations all come from that copy.

### Where the lab and the brief differ

| In the lab | In this build, as the brief asks |
|---|---|
| The claim agent is a `create_agent` with `record_decision` | Our claim graph and tools stay as they are. Each run's claim agents are built from the version it uses |
| The judge's state is the agent's decision and rationale | The handler's decision, reason and reference beside the agent's decision, reason and section |
| `none` means no reasoning effort set | `none` is Luna's real level. No effort set is recorded as `default` |
| A version's scores average every run | Only whole-set evaluations run by rounds count |
| One budget for the whole lab, for evaluations | A spending limit for each round, covering the improver's model calls, every evaluation in the round (including its first ones) and the judge |
| The estimate is 3 × 25 claims × the highest cost per claim | The evaluation's claims × the highest cost per claim seen so far for its model. A model with no runs yet uses the current model's figure, scaled up by the larger of the two price ratios |
| Prices are strings | Prices are numbers, in dollars per million input and output tokens, in `data/models.json` |
| The improver's prompt says the agent can't see the manual or the history | The instructions are written as goals. They describe what the claim agent works from, including the manual, the history and its tools, and say that a change never names a claim |
| `InMemorySaver`, approvals in a notebook cell | A `PostgresSaver` of its own with `durability="sync"`, and approvals on the Improvement page. A waiting round survives a restart |
| `propose_change` saves the version at once | Nothing is recorded until a handler approves. The version becomes current only if the rule keeps it |
| The improver sees the wrong claims and the five right ones it explained least well, with the grade | The same view, plus the judge's two checks, the earlier rounds and what's left of the round's limit |

### Rounds

A round goes through these stages, and the Improvement page shows each one as it happens:

1. **First evaluations (1, 2 or 3 of 3).** This stage runs only if the current version doesn't yet have one whole-set round evaluation on the evaluation set and two on the held-out set. The round runs just the ones that are missing.
2. **Improver working.** The improver follows the recipe the round started with.
3. **Change waiting for approval.** The page shows the change to the instructions as a diff, with the model and reasoning effort before and after. A rejection sends the handler's reason back to the improver, which may propose again.
4. **Evaluations (1, 2 or 3 of 3).** The new version runs once on the evaluation set and twice on the held-out set.
5. **Verdict.** The backend keeps the version or rolls it back by the rule, comparing the average of its held-out runs with the current version's scores. A version with no grade is rolled back, and so is one whose evaluations were stopped or that the round couldn't afford to evaluate.
6. **Recipe waiting for approval.** This works like stage 3, with the recipe's diff.
7. **Finished** or **stopped**. A round in which the improver proposes nothing finishes with no version tried. If a round is stopped before its verdict, by a handler or by a restart, the current version stays as it was. If it's stopped after its verdict, the verdict stands. A round waiting for approval survives a restart.

### Our records

New tables, all owned by `backend/db.py` and rebuilt by `npm run reset`:

| Table | What it holds |
|---|---|
| `config_versions` | Number, instructions, model, reasoning effort, what changed, the reason, proposed by, approved by, when, and the round it came from. Version 1 is seeded from `backend/instructions/claim.md` with Luna at `low` |
| `recipe_versions` | The same for the recipe. Version 1 is seeded from `backend/instructions/recipe.md`, which holds the lab's first recipe |
| `settings` | One row for each setting. The approval limit is seeded from `data/company.json` and the rest from the new `data/improvement.json` |
| `setting_changes` | Each change: the setting, the old and new values, who made it and when |
| `rounds` | Its id, thread id, stage and progress, the recipe version it follows, its copy of the settings, the version tried, the improver's reason, the held-out scores before and after, the verdict and why, the proposal waiting, and its start and end |
| `round_decisions` | Each approval or rejection: the round, change or recipe, the decision, the reason, the handler and the time |
| `improver_calls` | Each of the improver's model calls: the round, its tokens and its cost |

Changed tables: `handlers` gets an `email` column. `handler_decisions` gets `reference` (it already has `reason`). `claims` gets `approval_limit`, the limit its decision was made under. `runs` gets `config_version` and `round_id`. `run_claims` gets the judge's `grade`, `letter`, `same_grounds`, `same_section` and `judge_cost`.

### The API

New and changed operations. Each has an `operation_id`, a one-line docstring and no optional inputs. "Signed in" means the operation needs a valid token. "Senior" means it needs a handler who can approve over the limit.

| Operation | Method and path | Who |
|---|---|---|
| `get_me` | `GET /api/me` | Signed in |
| `sign_off_claim` | `POST /api/claims/{claim_id}/sign-off`, with no body: the signed-in handler signs off | Senior |
| `start_dispatch`, `start_evaluation` | as today | Signed in |
| `get_settings` | `GET /api/settings`: the settings, their latest changes and the models allowed | Open |
| `change_settings` | `PUT /api/settings` | Senior |
| `list_versions` | `GET /api/configuration/versions`: every version with its held-out scores and its diff from the version before | Open |
| `get_agent_version` | `GET /api/configuration/versions/{number}/agent`: the instructions as the claim agent receives them, with the model and effort, and no scores | Open, used by the claim agent |
| `list_recipes` | `GET /api/recipes`: every version of the recipe, with its diff | Open |
| `list_rounds`, `get_round` | `GET /api/rounds`, `GET /api/rounds/{round_id}` | Open |
| `start_round` | `POST /api/rounds/start` | Senior |
| `stop_round` | `POST /api/rounds/{round_id}/stop` | Senior |
| `approve_proposal`, `reject_proposal` | `POST /api/rounds/{round_id}/approve`, `POST /api/rounds/{round_id}/reject` with a reason | Senior |
| The service's round writes | `create_round`, `record_round_stage`, `record_proposal`, `record_round_decision`, `record_improver_call`, `create_version`, `create_recipe`, `get_improver_view`, `request_round_evaluations`, `decide_version`, `finish_round` | Open, like `/api/runs`, until Week 3 |

Reads stay open, because the claim agent reads claims without a sign-in until Week 3 brings an API key. Every page of the dashboard still needs a signed-in handler.

## Phase 1: Handlers sign in

**What it builds**

- `data/handlers.json`: Marcus Oyelaran and Priya Raman get `can_approve_over_limit: false`. Seeding stores each handler's email in its own column.
- `backend/auth.py`: reads `VITE_SUPABASE_URL` once from the environment. It checks the bearer token with PyJWT's `PyJWKClient` against `/auth/v1/.well-known/jwks.json` under that URL, with the audience `authenticated`, and finds the handler by the token's email. A missing or invalid token returns 401, and an email that isn't a handler returns 403. A `Senior` dependency also returns 403 for a handler who can't approve over the limit, with the reason in the message.
- `sign_off_claim` signs off as the signed-in handler, and `start_dispatch` and `start_evaluation` need a sign-in. `get_me` returns the signed-in handler.
- `dashboard/src/supabase.ts`: the dashboard's only Supabase client. It uses `createClient(VITE_SUPABASE_URL, VITE_SUPABASE_PUBLISHABLE_KEY)` and `signInWithPassword`. `api.ts` sends the session's access token with every action.
- A sign-in page with email and password and no sign-up link, shown whenever there's no session. The header shows the signed-in handler's name and role, with a Sign out button.
- The sign-off panel loses its list of handlers. A senior handler presses "Sign off $1,150.00". Anyone else sees "Only a senior handler can sign off payouts over $1,000.00" and no button.
- `dashboard/vite.config.ts`: `envDir` is the repo root for `npm run dev` only. Vitest sets its own values, and the e2e dashboard runs in a mode of its own with the stand-in's values.
- `e2e/auth-stand-in.mjs` on port 8004: it signs tokens with a key of its own, answers `/auth/v1/token?grant_type=password` for the three handlers, serves its JWKS, and answers the browser's cross-origin checks. The e2e backend and dashboard point at it, and every spec signs in through a shared helper.
- The backend's unit tests sign tokens with a test key, served through a stand-in JWKS client.

**Success criteria**

- [x] `uv run pytest backend` passes, with tests that:
  - [x] `sign_off_claim`, `start_dispatch` and `start_evaluation` each return 401 without a token, with an expired token and with a token signed by another key, and 403 for an email that isn't a handler. Nothing is recorded in any of these cases.
  - [x] Marcus Oyelaran gets 403 when he signs off a payout over the limit, and the claim stays waiting for sign-off. Dana Whitfield's sign-off records `HND-01` and the time.
  - [x] Seeding gives each handler an email, and Marcus and Priya `can_approve_over_limit: false`.
- [x] Vitest: the sign-in page shows when there's no session, a wrong password shows the error, the header shows the signed-in handler and signs out, and the sign-off panel shows the reason instead of a button for a handler who isn't senior. Coverage stays at least 80%.
- [x] `npm run e2e` passes, with every spec signing in through the Auth stand-in, plus `e2e/sign-in.spec.ts`: signing out shows the sign-in page, and Marcus sees why he can't sign off.
- [x] `curl -s -o /dev/null -w "%{http_code}" -X POST localhost:8000/api/dispatches/start -H 'content-type: application/json' -d '{"max_concurrency":1}'` prints `401`.
- [x] In the browser with the Playwright MCP server, Dana signs in at `localhost:5173` with `HANDLER_PASSWORD` against our Supabase project, and the header shows "Dana Whitfield, Senior Claims Handler".
- [x] `npm run check` passes.

## Phase 2: The configuration's versions and the Settings page

**What it builds**

- `config_versions` and `recipe_versions`, seeded with version 1 of each. Version 1 is `claim.md` with `openai/gpt-6-luna` at `low`, and the recipe is the lab's first recipe in the new `backend/instructions/recipe.md`. `list_versions` and `list_recipes` return each version with its diff from the one before, worked out with `difflib` as in the lab.
- `get_agent_version` takes the place of `get_instructions` for the claim agent. It returns a version's instructions, ending with the contents of the wording and the manual as today, with its model and effort and no scores.
- Each dispatch and evaluation records the current version in `config_version`. `main.work` builds the claim agent from its run's version: instructions, model and effort. A claim worked with no run, from the command line or after a sign-off, uses the current version. `model_settings` records no reasoning effort as `default`, and `none` is passed to the model as Luna's real level.
- With `MODEL_NAME` set, the agent builds every claim agent on that model at `default` and the runs record it. The backend then lists that model as the only one allowed, at a price of 0.
- `data/improvement.json` (new), with the lab's values: objectives of 0.6 on held-out accuracy and 1.0 on the grade, noise and tolerance as in the lab, a spending limit of $0.50 for each round, and 25 claim agents at once. `data/models.json` (new) lists the lab's three models with their efforts and their prices as numbers.
- `settings` and `setting_changes`. Every part of the product reads the approval limit from the database: `decide_claim`, `pay_claim`, `sign_off_claim` and `calculate_payout`. A decision records the limit it was made under, and the payment and the sign-off use that limit.
- Shared pieces for every new page, also used in phase 6: `PageHeader` (a title, one line on what the page is for, and the page's actions), `ConfirmDialog` (the dashboard's own `<dialog>`), `Diff` (additions and removals in color, with line numbers), and states for loading, empty and errors.
- The Configuration page (`#/configuration`) takes the place of the Instructions page. It shows the current version, then every version with what changed, the reason, who proposed and approved it and when, and its held-out scores (shown as "No scores yet" until a round has run it). Each version opens to its diff from the one before, and to the instructions exactly as the agent receives them.
- The Settings page (`#/settings`): every setting with who changed it last and when. A senior handler can edit them, and each change asks for confirmation in `ConfirmDialog`. Anyone else sees the values read only, with the reason. The page lists the models allowed with their efforts and prices, read only. The appearance switch (light, dark or the same as the computer) is kept in `localStorage` and sets `data-theme` on the page. `styles.css` sets the colors from that attribute as well as from `prefers-color-scheme`.

**Success criteria**

- [x] `uv run pytest` passes, with tests that:
  - [x] Seeding makes version 1 of the configuration and of the recipe, and the settings with the lab's values, an approval limit of 1,000 and 25 agents at once.
  - [x] A dispatch and an evaluation each record the current version, and the claim agent's model and instructions come from that version (with a stub model that records what it was built with).
  - [x] `get_agent_version` holds no scores.
  - [x] After the approval limit changes to 1,500, an approval of $1,250.00 is decided straight through, while a claim approved for $1,250.00 before the change still needs a sign-off.
  - [x] `change_settings` records who and when, returns 401 without a sign-in, and returns 403 for Marcus Oyelaran with nothing changed.
  - [x] With `MODEL_NAME` set, runs record that model at `default`, and it's the only model allowed, at $0.
- [x] Vitest covers the Configuration page (versions and diff), the Settings page (editing for a senior handler, read only with the reason for anyone else, and the confirmation), the appearance switch and `Diff`. Coverage stays at least 80%.
- [x] `e2e/configuration.spec.ts` takes the place of `e2e/instructions.spec.ts`. `e2e/settings.spec.ts` changes a setting through the dialog and switches the theme, and the page background follows (`#04232E` in dark mode).
- [x] In the browser: the Configuration page shows version 1, and the Settings page shows the lab's values and the three models.
- [x] `npm run check` passes.

## Phase 3: The judge

**What it builds**

- Seeding stores each label's `reference` beside its `reason`. This is the one change for which I open `data/evals/`, as the brief allows.
- `backend/judge.py`, the only code that calls the Decisions endpoint. It calls Jev (`typesafe/jev-1.13`) with the `openrouter` package, the lab's rubric and the lab's three questions, reworded for the agent's reason and section. The state is the handler's decision, reason and reference beside the agent's decision, reason and section. It passes `server_url` on each call from an origin read once from the environment (`JUDGE_URL`, by default `https://openrouter.ai`). Each call times out after 10 seconds with the SDK's retries turned off.
- The grade is Jev's `score`, and the letter is the level with the highest probability, never the score rounded. The two checks are kept as probabilities and shown as yes when above 0.5. The judge's cost is the cost in its response.
- `finish_run` on an evaluation grades its copies in parallel before it returns, so finishing stays under 20 seconds. A copy the agent didn't decide gets an F without asking the judge. A copy the judge couldn't grade shows as not graded and is left out of the average. A run with no graded claims has no grade. With `MODEL_NAME` set, the judge isn't called and every copy shows as not graded.
- The measures add the average `grade`. The evaluation's judge cost is recorded apart from the claim agent's model cost. The Scoreboard adds the grade and the judge cost to each evaluation. An evaluation's page shows each copy's letter and grade, with yes or no for same grounds and same section.
- `e2e/judge-stand-in.mjs` answers the Decisions endpoint for the e2e backend. Unit tests use a stub judge.

**Success criteria**

- [x] `uv run pytest backend` passes, with tests that:
  - [x] The letter is the most likely level when it differs from the rounded score. For example, probabilities of 0.4, 0.0, 0.3 and 0.3 give a score of 1.5 and the letter F.
  - [x] A copy the agent didn't decide is graded F with no call to the judge.
  - [x] A copy whose judge call fails or times out is not graded and is left out of the average, and a run where every call fails has no grade.
  - [x] The judge's cost is recorded with the evaluation and isn't counted in the model cost per claim.
  - [x] No operation returns a held-out claim's `reason` or `reference`.
  - [x] `finish_run` grades 25 copies in parallel within 20 seconds when each stub call takes 9 seconds.
- [x] `uv run pytest agent` passes. The claim agent's modules still have no way to the scores or the handlers' decisions: a test checks that no route `agent/tools.py`, `main.py`, `graph.py` or `dispatcher.py` calls is an evaluation read, a round operation or the improver's view.
- [x] Vitest and `e2e/scoreboard.spec.ts` show the grade on the Scoreboard and the grade with the two checks on an evaluation's page, against the judge stand-in.
- [x] One live call: `uv run --env-file .env python -c` on `backend.judge` grades the handler's own reason for CLM-1001 as B or A, and a different claim's reason as F, as in the lab.
- [x] `npm run check` passes.

## Phase 4: Rounds and the improver

**What it builds**

- `backend/improvement.py`:
  - Version scores: the averages of the whole-set evaluations that rounds ran on a version, on each set.
  - The rule: the lab's `compare` and `keep_or_roll_back`, applied to a round's copy of the settings. Cost and time are compared as fractions of the old value, accuracy and the grade as differences. A version without a grade is rolled back, and so is one whose evaluations were stopped.
  - The improver's view: the current version and its scores on both sets. From its latest round evaluation on the evaluation set, it adds the wrong claims and the five right ones with the lowest grades, each with the handler's decision and reason beside the agent's and the judge's grade and two checks. It also has the earlier rounds, the round's objectives, noise and tolerance, the rule in words, what's left of the round's spending limit, and the models allowed. From the held-out set, it has the scores and nothing else.
  - Spending: what a round has spent is its improver calls, its evaluations' model calls and their judge costs. The estimate is the evaluation's claims × the highest cost per claim seen so far for its model, scaled for a model with no runs yet. `request_round_evaluations` refuses evaluations whose estimate is more than what's left. Once a round has spent its limit, or has been stopped, `start_claim` refuses every claim in its evaluations, and those evaluations end as stopped.
  - A round can't record anything once it's stopped, and only one round is open at a time.
- `agent/improver.py`:
  - The lab's `create_agent` on GPT-6 Luna at `medium`, with `parallel_tool_calls=False`, model calls capped at 30 for each round, and its instructions written as goals wrapped around the recipe.
  - The four tools, `read_results`, `propose_change`, `run_evaluation` and `propose_recipe`, through `agent/improver_api.py`, its own client.
  - `HumanInTheLoopMiddleware` on the two propose tools, a `PostgresSaver` of its own with `durability="sync"` (in-memory in the tests), and a new thread id for each round.
  - Each model call's tokens and `usage.cost` are recorded with the round.
  - The improver's traces go in one Langfuse session named after the round, and its evaluations' claims are tagged with the round as well as their run.
- `run_evaluation` asks the backend to approve the three evaluations, then runs them through `dispatcher.evaluate` with the round's number of claim agents, each in a fresh `contextvars.Context`. Then it asks the backend for the verdict and returns it to the improver.
- `agent/service.py`:
  - `POST /rounds` starts a round. `POST /rounds/{round_id}/decision` approves or rejects with the handler, recording the decision with the backend before it resumes the improver. `POST /rounds/{round_id}/stop` stops the round.
  - Each stretch of work is a job under the one-run rule, and a refusal names what is running.
  - A proposal outside the models allowed is rejected at once, without reaching a handler.
  - When the service starts, a round that was mid-stretch is marked stopped, and a round waiting for approval is left as it is.
- The backend's `start_round`, `approve_proposal`, `reject_proposal` and `stop_round` check the senior handler, pass on to the service, and return its refusals. `stop_round` marks the round stopped before it tells the service.

**Success criteria**

- [x] `uv run pytest` passes, on a stub model and a stub judge, with tests for each item in the brief's "What done looks like" that this phase covers:
  - [x] A version kept, and versions rolled back for missing an objective, for a measure that got worse beyond its tolerance, for no measure improving beyond its noise, and for having no grade. Each uses measures worked out by hand, including cost and time as fractions and accuracy and the grade as differences.
  - [x] A version's scores count only the whole-set evaluations its rounds ran, not Scoreboard evaluations or tiny ones.
  - [x] The improver's view holds nothing from the held-out set except its scores: no claim ids, decisions, reasons or rationales.
  - [x] A proposal changes nothing until it's approved. A rejection's reason reaches the improver in its next tool message. A proposal outside the models allowed goes back to the improver with no round decision recorded. An approval is refused while a dispatch runs, with nothing recorded.
  - [x] An evaluation is refused when its estimate is more than what's left of the round's limit, and a round that spends its limit partway through an evaluation leaves that evaluation stopped and its version rolled back.
  - [x] A round stopped before its verdict leaves the current version as it was. A round stopped after it keeps its verdict. A round keeps its settings when they change partway through.
  - [x] A round whose current version already has its three runs goes straight to the improver.
  - [x] A round waiting for approval is resumed by a new improver from the saved checkpoint (in-memory saver shared across builds).
  - [x] `start_round`, `stop_round`, `approve_proposal` and `reject_proposal` each return 401 without a sign-in and 403 for Marcus Oyelaran.
- [x] `uv run pytest agent` still passes the test that the claim agent's modules can't reach the scores, the handlers' decisions or the improver's view.
- [x] `npm run check` passes.

One change from this plan: an approval's version or recipe is created by `record_round_decision` in the same transaction as the decision, in place of separate `create_version` and `create_recipe` operations, so an approval can never be recorded without what it approved.

## Phase 5: The Improvement page

**What it builds**

- The Improvement page (`#/improvement`):
  - A senior handler starts a round, and stops an open one after confirming in `ConfirmDialog`. Anyone else sees the controls disabled, with the reason.
  - The open round, refreshed every second, shows its stage and progress: "First evaluations, 2 of 3", "Improver working", "Change waiting for approval", "Evaluations, 1 of 3", the verdict, "Recipe waiting for approval", and finished or stopped. It also shows what it has spent against its limit.
  - A proposal waiting for approval shows its reason, the instructions as a diff, and the model and effort before and after. Approve asks for confirmation. Reject asks for a reason in the dialog. A recipe proposal shows its diff the same way.
  - The rounds so far, newest first: the recipe version, the version tried, the improver's reason, the held-out scores before and after, the verdict and why, who approved or rejected what and when, and the cost.
  - An SVG chart of held-out accuracy and grade for each version tried, with kept versions marked apart from rolled-back ones.
  - The recipe's versions, each opening to its diff.
- The Configuration page's versions show the round they came from, with a link to it.
- `e2e/agent-stand-in.mjs` records round starts, decisions and stops, as it does dispatches.

**Success criteria**

- [x] Vitest covers each stage's display, a proposal with its diff and model change, approving and rejecting through the dialog, the disabled controls for a handler who isn't senior, the rounds list, the chart and the recipe versions. Coverage stays at least 80%.
- [x] `e2e/improvement.spec.ts` passes. Signed in as Dana, the test starts a round (the stand-in records it) and plays out the round through the API: first evaluations, then a proposal. The page shows the proposal's diff. Dana rejects it with a reason, and the stand-in receives the reason with her id. A second proposal is approved, and the page shows the evaluations and the verdict. Signed in as Marcus, the controls are disabled with the reason.
- [x] In the browser, the Improvement page shows its empty state ("No rounds yet", with what starting one does) and the open round's stage, in light and dark mode.
- [x] `npm run check` passes.

**Changes from the plan**

- The open round's panel is the round in full, with its stage and proposal added, so each round has one panel; the round shown below the list is the one chosen, or the newest that isn't open.
- `get_round` gives each of the round's evaluations its claim count, as `list_evaluations` does, so the dashboard reads them with the same type.
- The browser check used a short Playwright script on scratch servers with the e2e stand-ins for Supabase Auth and the judge, since the Playwright MCP server wouldn't connect. The rounds were played through the API, as the improver would.

## Phase 6: The look of the whole dashboard, the live runs and the documents

**What it builds**

- Every page uses `PageHeader` and the same spacing scale. The navigation (Queue, Scoreboard, Improvement, Configuration, Settings) shows where you are. Tables line up, with numbers right-aligned in JetBrains Mono with tabular figures and their units. Statuses are shown with a color and a word, buttons look alike, and loading, empty and error states say what to do next. Panels keep their size as data refreshes, so nothing jumps. Nothing on the existing pages changes how it works.
- The live runs, below, then the design review and its fixes.
- `docs/SPEC.md` gets the approval limit as a setting, the improver reading the evaluation set's decisions and reasons, the sign-in, the improver, and what the team needs to see. "No sign-in" comes out of "Not for now". I'll also update `docs/TECH_STACK.md`, `docs/PROCESS.md` (the new stand-ins, `HANDLER_PASSWORD` for browser checks, the new `.env` lines), `docs/CODE_STANDARDS.md`, `docs/STATUS.md` and `data/README.md`.

**Success criteria**

- [x] `npm run check` is green with `.env` moved out of the way, then put back.
- [x] Vitest and e2e still pass for every existing page, with no change in behavior.
- [x] After one `npm run reset`, with `npm run dev` running and the default model, checked with the Playwright MCP server:
  - [x] Signed in as Dana Whitfield, I run two rounds from the Improvement page. In the first, I reject the first proposal with a reason, approve the next proposal and approve the rest. Each stage shows on the page as it happens. Afterwards, the rounds show the scores before and after, the verdict and the cost.
  - [x] The Configuration page shows the versions and their diffs.
  - [x] Through Langfuse's API, each round's improver traces are found in one session.
  - [x] I report how far version 1's two held-out runs differed on each measure, beside the noise and tolerance.
  - [x] I start a dispatch at N=25 on the current version, and it records that version.
  - [x] Signed in as Marcus Oyelaran, a payout waiting for sign-off can't be signed off, and the settings can't be changed: the pages say why, and the API refuses.
  - [x] Signed in as Dana Whitfield, the same payout is signed off and paid.
  - [x] I report what the live checks spent: under $1 on GPT-6 Luna.
- [x] I take screenshots of every page in light and dark mode. A fresh subagent reviews them once, as a senior product designer would, against `docs/BRAND.md` and point 8 of the brief, and I fix what it finds.
- [x] The documents above describe the product as it now is.
- [x] `npm run check` passes, and I report the results.

**Changes from the plan**

- The live checks ran against a backend on port 8020 and a dashboard on port 5190, started with today's `.env`, because the `npm run dev` already running had started before phase 1 added `VITE_SUPABASE_URL` to `.env`, so its backend couldn't check a sign-in. The agent's service and its calls to the backend were `npm run dev`'s own, on the same Supabase. The browser checks used short Playwright scripts, since the Playwright MCP server wouldn't connect.
- The first live round showed that each panel refreshing every second piled up requests when Supabase's reads took longer than that, and an approval waited over 30 seconds behind them. Each panel now loads again a second after its last answer, which round 2 and the later checks ran on.
- Round 1's recipe approval was sent again through the API after the page's first attempt was held up that way; it went through in 2.6 seconds.
- The design review's fixes: the current page marked apart from the Sign out button, which is now outlined; the agent's bold text shown bold; model costs always to four places; row headers ruled and sized like the rest of a table; names, and a time's AM or PM, kept on one line; the policy's trip on a line of its own; the whole diff shown, with stronger colors in dark mode and colored signs; the Queue's claims under a heading and before the latest dispatch; the Scoreboard's labels kept with their controls; the evaluation's five headline measures larger than the rest; the round's model as a labeled fact; a stronger selected row in dark mode; and the Configuration page naming rounds as "Round 2", for which `list_versions` gives each version its round's number.
- Two of the review's suggestions weren't taken. The Evaluation page keeps its run id as its title, as the Claim page keeps the claim id, since handlers find runs by id on the Scoreboard and the Improvement page; the set and the start time are on the line below. A diff's caption keeps its counts without the version numbers, which the heading above it already gives.

## Not in this plan

- An API key for the agent's calls to the backend. That comes in Week 3, so reads and the service's writes stay open.
- Changing the policy wording, the claims manual (which still mentions the $1,000 limit), the claim agent's graph or its tools.
- Rejecting a held payout, real payments and messages to customers.
- The lab's challenge of offering the short policy wording as a lever.

## Choices for you to review

1. **`npm run reset`, not `npm run seed`.** The brief says `npm run seed`, but our build calls it `npm run reset`. I'll keep `reset`, which also takes the configuration and the recipe back to version 1 and empties the rounds.
2. **CODE_STANDARDS rules 7, 13 and 14.** The brief cites them, but our `docs/CODE_STANDARDS.md` has only six rules. I'll add rules with the same intent. Rule 7: each part reaches the backend and outside services through one client module of its own (the claim agent through `agent/tools.py`, the improver through `agent/improver_api.py`, the dashboard through `api.ts`, and Supabase only through `supabase.ts`). Rule 8: an agent's instructions are written as goals, while data it follows, such as a recipe, may be a list of steps.
3. **No `agent/api.py` in our build.** The claim agent reaches the backend through `tools.backend()`, from several modules, and there's no `test_the_agent_cant_read_the_scoreboard`. I'll add a test that checks the routes those modules call, instead of their function names.
4. **Time per claim may decide verdicts.** In our build a claim took about 90 to 111 seconds at N=25, mostly waiting for a database connection, and that wait varies from run to run. With the lab's 25% tolerance on time, a version could be rolled back for time alone. I'll report version 1's spread in phase 6. If it's wider than the tolerance, you can widen it on the Settings page.
5. **Live spend.** The two rounds work about 225 claims (version 1's three first runs and each new version's three), and the dispatch 25 more: about $0.30 at today's cost per claim, plus the improver and the judge. Each round stays within its $0.50 limit, and the OpenRouter credit limit from the lab covers everything.
