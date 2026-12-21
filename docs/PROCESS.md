# Process

`uv sync` and `npm install` at the repo root install everything, including a git pre-commit hook. `npm run dev` starts three servers: the backend, the agent's service and the dashboard. It passes `.env` to the backend and the agent's service, with `uv run --env-file .env`, as `npm run agent` and `npm run reset` do. No product code reads `.env`, and the tests never see it.

`npm run check` runs every check:

- Python: ruff (lint and format), pyright, and pytest with 80% coverage
- TypeScript: ESLint, Prettier, tsc, and vitest with 80% coverage
- Playwright end-to-end tests, with their own backend on SQLite and stand-ins, so they never reach Supabase, OpenRouter or the servers `npm run dev` starts:
  - `e2e/agent-stand-in.mjs`, for the agent's service, on port 8003: it records each pick-up, each start of a dispatch, an evaluation or a round, and each decision on a round's proposal and each round stopped
  - `e2e/auth-stand-in.mjs`, for Supabase Auth, on port 8004: it signs tokens with a key of its own and serves its public keys, and every handler's password is `e2e-password`
  - `e2e/judge-stand-in.mjs`, for OpenRouter's Decisions endpoint, on port 8005: it grades B when the agent's decision is the handler's and F when it isn't

The pre-commit hook runs the format, lint, type and unit test checks on every commit.

## Planning

When asked to plan, as in "Please plan the pilot", write the plan to `docs/PLAN.md` and write no code.

- Split the work into phases, usually 5 or 6, each building on the last.
- Give each phase detailed success criteria that you can verify yourself: tests that pass, commands and their output, API calls and their responses, and pages you check in the browser with the Playwright MCP server. Write each one as a checkbox.
- Every page needs a signed-in handler. For browser checks against `npm run dev`, sign in as Dana Whitfield (`dana.whitfield@undercover.example`) or Marcus Oyelaran (`marcus.oyelaran@undercover.example`) with the password in `HANDLER_PASSWORD` in `.env`, without repeating it.
- Then stop and wait until you are asked to implement the plan.

## Implementing

When asked to implement the plan, as in "Please implement the plan for the pilot", build every phase in order without stopping. For each phase:

1. Build it, with tests.
2. Check every success criterion and fix whatever fails.
3. Tick off its criteria in `docs/PLAN.md` and update `docs/STATUS.md`.
4. Commit. The pre-commit hook runs the checks; if it fails, fix the problem and commit again.

When the last phase is done, run `npm run check` and report the results.

## Rules

- Add tests with each change. Tests never call a model, the judge or Supabase Auth; use a stub model and the stand-ins.
- Outside a plan, commit each change once you have checked it.
- Run `npm run check` before you hand work over.
- Never use `git commit --no-verify`.
- Never lower a threshold, turn off a rule or exclude a file to get a green run. If a rule looks wrong, stop and ask.
- Keep `docs/STATUS.md` up to date.
- Never push.
- Don't open `data/evals/` unless you're asked to.
- Live runs with the real model start with one `npm run reset`, then use a dispatch or an evaluation of the five `tiny` claims unless a plan asks for more. `npm run dev` reads `.env` when it starts, so restart it after adding a line to `.env`.
- Everything must work on Windows: write `package.json` scripts as `uv run` commands or `.mjs` files.
