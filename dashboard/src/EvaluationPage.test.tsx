import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { EvaluationPage } from "./EvaluationPage";
import { evaluation } from "./scoreboard.testing";
import { stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const PATH = "/api/evaluations/evaluation-1a2b3c4d";

function cells(row: HTMLElement) {
  return within(row)
    .getAllByRole("cell")
    .map((cell) => cell.textContent);
}

it("shows the measures, then each claim beside the handler's decision", async () => {
  stubApi({ [PATH]: evaluation });
  render(<EvaluationPage runId="evaluation-1a2b3c4d" />);
  expect(
    await screen.findByRole("heading", { name: "evaluation-1a2b3c4d" }),
  ).toBeDefined();
  expect(screen.getByText("The evaluation set, tiny claims")).toBeDefined();
  expect(screen.getByText("openai/gpt-6-luna, low reasoning")).toBeDefined();
  const facts = screen
    .getAllByRole("term")
    .map((term) => [term.textContent, term.nextElementSibling?.textContent]);
  expect(facts).toEqual([
    ["Decisions right", "60%"],
    ["Right with the payout", "40%"],
    ["Judge's grade", "1.60"],
    ["Cost of mistakes", "$2,760.00"],
    ["Straight through", "80%"],
    ["Model cost per claim", "$0.0200"],
    ["Judge's cost", "$0.0001"],
    ["Time per claim", "20s"],
    ["Run time", "2m 30s"],
  ]);
  const table = within(
    screen.getByRole("region", {
      name: "Each claim against the handler's decision",
    }),
  );
  const [right, undecided, missed] = table.getAllByRole("row").slice(1);
  expect(cells(right)).toEqual([
    "CLM-1007-E4",
    "Greg Kowalski",
    "Decided",
    "Approve $50.00",
    "Approve $50.00",
    "Right",
    "",
    "B 2.30",
    "Yes",
    "Yes",
    "10s",
    "$0.0100",
  ]);
  expect(within(right).getByText("B").className).toBe("letter letter-B");
  expect(right.className).toBe("");
  expect(cells(undecided).slice(3, 10)).toEqual([
    "Refer $0.00",
    "Undecided",
    "Right",
    "",
    "F 0.00",
    "No",
    "No",
  ]);
  expect(cells(missed).slice(3, 10)).toEqual([
    "Approve $825.00",
    "Decline $0.00",
    "Miss",
    "$1,500.00",
    "Not graded",
    "",
    "",
  ]);
  expect(missed.className).toBe("miss");
  expect(within(missed).getByText("Miss").className).toBe("result miss");
  expect(
    table.getByRole("link", { name: "CLM-1021-E4" }).getAttribute("href"),
  ).toBe("#/claims/CLM-1021-E4");
});

it("waits for the end of an evaluation for its measures", async () => {
  stubApi({
    [PATH]: { ...evaluation, status: "running", measures: null, seconds: 42 },
  });
  render(<EvaluationPage runId="evaluation-1a2b3c4d" />);
  expect(
    await screen.findByText(/The measures come when the evaluation ends/),
  ).toBeDefined();
  expect(screen.getByText("Running")).toBeDefined();
  expect(screen.getByText("42s")).toBeDefined();
});

it("says so when the evaluation can't be loaded", async () => {
  stubApi({});
  render(<EvaluationPage runId="evaluation-1a2b3c4d" />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "This evaluation can't be loaded right now. Check that the backend is running; the page keeps trying.",
  );
  expect(
    screen
      .getByRole("link", { name: "Back to the scoreboard" })
      .getAttribute("href"),
  ).toBe("#/scoreboard");
});
