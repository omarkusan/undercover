import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Run } from "./api";
import { TodoPanel } from "./TodoPanel";
import { stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const running: Run = {
  run_id: "run-1",
  started_at: "2026-11-23T18:00:00+00:00",
  max_claims: 5,
  status: "running",
  todos: [
    { text: "Work CLM-1001: trip delay, $420.00", status: "done" },
    {
      text: "Work CLM-1008: trip cancellation, $2,440.00",
      status: "in_progress",
    },
    { text: "Work CLM-1011: baggage, $1,950.00", status: "left_for_handler" },
    { text: "Check for missed claims", status: "to_do" },
  ],
  summary: null,
  finished_at: null,
};

function panel() {
  return within(screen.getByRole("region", { name: "The agent's to-do list" }));
}

it("says so before the first run", async () => {
  stubApi({ "/api/runs/latest": null });
  render(<TodoPanel />);
  expect(await screen.findByText("No run yet.")).toBeDefined();
});

it("shows the run's list, with each item's status and how far it has got", async () => {
  stubApi({ "/api/runs/latest": running });
  render(<TodoPanel />);
  const items = await screen.findAllByRole("listitem");
  expect(items.map((item) => item.textContent)).toEqual([
    "DoneWork CLM-1001: trip delay, $420.00",
    "In progressWork CLM-1008: trip cancellation, $2,440.00",
    "Left for a handlerWork CLM-1011: baggage, $1,950.00",
    "To doCheck for missed claims",
  ]);
  expect(within(items[2]).getByText("Left for a handler").className).toBe(
    "status status-left_for_handler",
  );
  expect(panel().getByText("Running").className).toBe(
    "status status-in_progress",
  );
  expect(panel().getByText("Up to 5 claims")).toBeDefined();
  expect(panel().getByText("1 of 4 done")).toBeDefined();
});

it("waits for the agent to write its list", async () => {
  stubApi({ "/api/runs/latest": { ...running, todos: [] } });
  render(<TodoPanel />);
  expect(
    await screen.findByText("The agent hasn't written its list yet."),
  ).toBeDefined();
});

it("shows the summary when the run finishes", async () => {
  stubApi({
    "/api/runs/latest": {
      ...running,
      status: "finished",
      summary: "Worked 4 claims. One is left for a handler.",
    },
  });
  render(<TodoPanel />);
  const summary = await screen.findByText(
    "Worked 4 claims. One is left for a handler.",
  );
  expect(summary.className).toBe("prose summary");
  expect(panel().getByText("Finished")).toBeDefined();
});

it("says why a run stopped", async () => {
  stubApi({
    "/api/runs/latest": {
      ...running,
      status: "stopped",
      summary: "The run stopped: TimeoutError",
    },
  });
  render(<TodoPanel />);
  const reason = await screen.findByText("The run stopped: TimeoutError");
  expect(reason.className).toBe("alert");
  expect(panel().getByText("Stopped").className).toBe(
    "status status-left_for_handler",
  );
});
