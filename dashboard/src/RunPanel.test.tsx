import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Dispatch } from "./api";
import { RunPanel } from "./RunPanel";
import { stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const running: Dispatch = {
  run_id: "dispatch-1a2b3c4d",
  number: 2,
  kind: "dispatch",
  status: "running",
  max_concurrency: 3,
  model: "openai/gpt-6-luna",
  reasoning_effort: "low",
  config_version: 1,
  started_at: "2026-12-01T09:00:00+00:00",
  finished_at: null,
  claims: [
    {
      claim_id: "CLM-1001",
      customer_name: "Maya Patel",
      status: "decided",
      decision: "approve",
      payout: 420,
      paid_amount: 420,
      started_at: "2026-12-01T09:00:01+00:00",
      seconds: 41.6,
      cost: 0.0123,
    },
    {
      claim_id: "CLM-1002",
      customer_name: "Tom Becker",
      status: "in_progress",
      decision: null,
      payout: null,
      paid_amount: null,
      started_at: null,
      seconds: 0,
      cost: 0,
    },
  ],
  seconds: 75,
  agent_seconds: 41.6,
  cost: 0.0123,
  summary: null,
};

function panel() {
  return within(screen.getByRole("region", { name: "The latest dispatch" }));
}

it("says so before the first dispatch", async () => {
  stubApi({ "/api/dispatches/latest": null });
  render(<RunPanel />);
  expect(await screen.findByText("No dispatch yet.")).toBeDefined();
});

it("shows a running dispatch with each claim, its cost and its times", async () => {
  stubApi({ "/api/dispatches/latest": running });
  render(<RunPanel />);
  const rows = await screen.findAllByRole("row");
  expect(rows).toHaveLength(3);
  const first = within(rows[1]);
  expect(
    first.getByRole("link", { name: "CLM-1001" }).getAttribute("href"),
  ).toBe("#/claims/CLM-1001");
  expect(first.getByText("Decided")).toBeDefined();
  expect(first.getByText("Approve")).toBeDefined();
  expect(first.getByText("$420.00")).toBeDefined();
  expect(first.getByText("42s")).toBeDefined();
  expect(first.getByText(/^\d{1,2}:\d{2}:01 [AP]M$/)).toBeDefined();
  const second = within(rows[2]);
  expect(second.getByText("In progress")).toBeDefined();
  expect(second.getByText("$0.0000")).toBeDefined();
  expect(panel().getByText("Running").className).toBe(
    "status status-in_progress",
  );
  expect(panel().getByText("dispatch-1a2b3c4d")).toBeDefined();
  const facts = panel()
    .getAllByRole("definition")
    .map((fact) => fact.textContent);
  expect(facts).toEqual(["3", "$0.0123", "1m 15s", "42s"]);
  expect(panel().queryByText("Summary")).toBeNull();
});

it("shows the summary from the records when the dispatch finishes", async () => {
  stubApi({
    "/api/dispatches/latest": {
      ...running,
      status: "finished",
      finished_at: "2026-12-01T09:01:15+00:00",
      summary: {
        approved: 2,
        declined: 1,
        referred: 1,
        waiting_for_sign_off: [{ claim_id: "CLM-1008", payout: 2440 }],
        left_for_handler: ["CLM-1011"],
        in_progress: ["CLM-1002", "CLM-1013"],
      },
    },
  });
  render(<RunPanel />);
  expect(await panel().findByText("Summary")).toBeDefined();
  const lines = panel()
    .getAllByRole("listitem")
    .map((line) => line.textContent);
  expect(lines).toEqual([
    "2 approved, 1 declined and 1 referred.",
    "Waiting for a sign-off: CLM-1008 ($2,440.00).",
    "Left for a handler: CLM-1011.",
    "Still in progress: CLM-1002, CLM-1013. The next dispatch carries them on.",
  ]);
  expect(panel().getByRole("link", { name: "CLM-1013" })).toBeDefined();
  expect(panel().getByText("Finished").className).toBe("status status-decided");
});

it("shows a stopped dispatch, and one with nothing to work", async () => {
  stubApi({
    "/api/dispatches/latest": {
      ...running,
      status: "stopped",
      claims: [],
      summary: {
        approved: 0,
        declined: 0,
        referred: 0,
        waiting_for_sign_off: [],
        left_for_handler: [],
        in_progress: [],
      },
    },
  });
  render(<RunPanel />);
  expect((await panel().findByText("Stopped")).className).toBe(
    "status status-left_for_handler",
  );
  expect(panel().getByText("There were no claims to work.")).toBeDefined();
  expect(panel().getAllByRole("listitem")).toHaveLength(1);
});
