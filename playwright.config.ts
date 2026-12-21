import { defineConfig } from "@playwright/test";

// The end-to-end tests run their own backend and dashboard, on ports of their
// own and with a SQLite database seeded fresh for each run, so they never touch
// the dev servers or their data, even when the shell has DATABASE_URL. The
// backend tells a stand-in for the agent's service about each sign-off, its judge
// calls a stand-in for OpenRouter's Decisions endpoint, and handlers sign in to a
// stand-in for Supabase Auth. The round of improvement runs last, as it gives
// version 1 scores and adds version 2, which the other tests expect not to have.
const backend = "http://127.0.0.1:8001";
const dashboard = "http://localhost:5174";
export const agentStandIn = "http://127.0.0.1:8003";
export const authStandIn = "http://127.0.0.1:8004";
export const judgeStandIn = "http://127.0.0.1:8005";

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/test-results",
  reporter: "list",
  use: { baseURL: dashboard },
  projects: [
    { name: "pages", testIgnore: /improvement\.spec\.ts/ },
    {
      name: "improvement",
      testMatch: /improvement\.spec\.ts/,
      dependencies: ["pages"],
    },
  ],
  webServer: [
    {
      command:
        "uv run -m backend.db && uv run -m uvicorn backend.main:app --port 8001",
      url: `${backend}/api/health`,
      env: {
        UNDERCOVER_DB: "e2e/undercover.db",
        DATABASE_URL: "",
        UNDERCOVER_AGENT: agentStandIn,
        VITE_SUPABASE_URL: authStandIn,
        JUDGE_URL: judgeStandIn,
        OPENROUTER_API_KEY: "sk-or-e2e",
        MODEL_NAME: "",
      },
    },
    {
      command: "node e2e/agent-stand-in.mjs",
      url: `${agentStandIn}/health`,
    },
    {
      command: "node e2e/auth-stand-in.mjs",
      url: `${authStandIn}/health`,
    },
    {
      command: "node e2e/judge-stand-in.mjs",
      url: `${judgeStandIn}/health`,
    },
    {
      command: "npx vite dashboard --port 5174 --strictPort --mode e2e",
      url: dashboard,
      env: {
        BACKEND_URL: backend,
        VITE_SUPABASE_URL: authStandIn,
        VITE_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_e2e",
      },
    },
  ],
});
