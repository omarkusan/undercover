import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ScoreboardPage } from "./ScoreboardPage";
import { finishedSummary, runningSummary } from "./scoreboard.testing";
import { Reply, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const START = "POST /api/evaluations/start";

function button() {
  return screen.getByRole<HTMLButtonElement>("button", {
    name: "Start evaluation",
  });
}

it("starts an evaluation of the set chosen, with N claim agents", async () => {
  const fetchMock = stubApi({
    "/api/evaluations": [],
    [START]: { run_id: "evaluation-1a2b3c4d" },
  });
  render(<ScoreboardPage />);
  expect(
    await screen.findByText(/^No evaluation yet\. Start one above/),
  ).toBeDefined();
  const claimAgents = screen.getByLabelText<HTMLInputElement>(
    "Claim agents at once",
  );
  expect(claimAgents.value).toBe("3");
  fireEvent.change(screen.getByLabelText("Claims"), {
    target: { value: "held_out" },
  });
  fireEvent.click(screen.getByLabelText("Only the five tiny claims"));
  fireEvent.change(claimAgents, { target: { value: "5" } });
  fireEvent.click(button());
  expect((await screen.findByRole("status")).textContent).toBe(
    "Started evaluation-1a2b3c4d.",
  );
  const start = fetchMock.mock.calls.find(
    ([path]) => path === "/api/evaluations/start",
  );
  expect(start?.[1]?.body).toBe(
    JSON.stringify({ max_concurrency: 5, claim_set: "held_out", tiny: true }),
  );
});

it("allows only 1 to 25 claim agents", () => {
  stubApi({ "/api/evaluations": [] });
  render(<ScoreboardPage />);
  const claimAgents = screen.getByLabelText("Claim agents at once");
  fireEvent.change(claimAgents, { target: { value: "26" } });
  expect(button().disabled).toBe(true);
  fireEvent.change(claimAgents, { target: { value: "25" } });
  expect(button().disabled).toBe(false);
});

it("says why an evaluation didn't start", async () => {
  const detail =
    "The agent's service isn't running, so the evaluation can't start. Start it with npm run dev.";
  stubApi({ "/api/evaluations": [], [START]: new Reply(503, { detail }) });
  render(<ScoreboardPage />);
  fireEvent.click(button());
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
});

it("says why a start failed when the backend can't be reached", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) =>
      path === "/api/evaluations"
        ? Promise.resolve(new Response("[]"))
        : Promise.reject(new Error("The network is down.")),
    ),
  );
  render(<ScoreboardPage />);
  fireEvent.click(button());
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The network is down.",
  );
});

it("lists the evaluations newest first with every measure", async () => {
  stubApi({ "/api/evaluations": [runningSummary, finishedSummary] });
  render(<ScoreboardPage />);
  const table = within(
    await screen.findByRole("region", { name: "Evaluations" }),
  );
  const rows = (await table.findAllByRole("row")).slice(1);
  expect(rows).toHaveLength(2);
  const [running, finished] = rows.map((row) =>
    within(row)
      .getAllByRole("cell")
      .map((cell) => cell.textContent),
  );
  expect(running).toEqual([
    "evaluation-5e6f7a8bopenai/gpt-6-luna, low",
    "Running",
    "The held-out set25 copies, 5 at once",
    "",
    "",
    "",
    "",
    "",
    "",
    "",
    "",
    "42s",
  ]);
  expect(finished).toEqual([
    "evaluation-1a2b3c4dopenai/gpt-6-luna, low",
    "Finished",
    "The evaluation set, tiny claims5 copies, 5 at once",
    "60%",
    "40%",
    "1.60",
    "$2,760.00",
    "80%",
    "$0.0200",
    "$0.0001",
    "20s",
    "2m 30s",
  ]);
  expect(
    table
      .getByRole("link", { name: "evaluation-1a2b3c4d" })
      .getAttribute("href"),
  ).toBe("#/scoreboard/evaluation-1a2b3c4d");
});

it("says so when the judge graded none of an evaluation's claims", async () => {
  stubApi({
    "/api/evaluations": [
      {
        ...finishedSummary,
        measures: { ...finishedSummary.measures, grade: null, judge_cost: 0 },
      },
    ],
  });
  render(<ScoreboardPage />);
  expect(await screen.findByText("Not graded")).toBeDefined();
});

it("marks a stopped evaluation", async () => {
  stubApi({ "/api/evaluations": [{ ...finishedSummary, status: "stopped" }] });
  render(<ScoreboardPage />);
  expect(await screen.findByText("Stopped")).toBeDefined();
});

it("says so when the evaluations can't be loaded", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  render(<ScoreboardPage />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The evaluations can't be loaded right now. Check that the backend is running; the page keeps trying.",
  );
});
