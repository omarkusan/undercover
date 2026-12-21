import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import {
  firstVersion,
  rolledBack,
  secondVersion,
  settings,
} from "./configuration.testing";
import { VersionChart } from "./VersionChart";

afterEach(cleanup);

const trying = {
  ...rolledBack,
  number: 4,
  kept: null,
  scores: {
    evaluation: null,
    held_out: {
      accuracy: 0.8,
      grade: 2.5,
      cost_per_claim: 0.001,
      seconds_per_claim: 30,
      runs: 2,
    },
  },
};

function chart() {
  render(
    <VersionChart
      versions={[trying, rolledBack, secondVersion, firstVersion]}
      objectives={settings.values.objectives}
    />,
  );
}

it("says so when no version has held-out scores", () => {
  render(<VersionChart versions={[firstVersion]} />);
  expect(
    screen.getByText(/No version has held-out scores yet\./),
  ).toBeDefined();
  expect(screen.queryByRole("figure")).toBeNull();
});

it("draws accuracy and the grade on charts of their own, oldest version first", () => {
  chart();
  const accuracy = within(
    screen.getByRole("figure", { name: "Held-out accuracy" }),
  );
  expect(
    accuracy
      .getAllByRole("img")
      .map((point) => point.getAttribute("aria-label")),
  ).toEqual([
    "Version 2, kept and current: 84%",
    "Version 3, rolled back: 70%",
    "Version 4, being tried: 80%",
  ]);
  const grade = within(
    screen.getByRole("figure", {
      name: "Held-out grade, from 0 for F to 3 for A",
    }),
  );
  // Version 3 has no grade, so it has no point on the grade's chart.
  expect(
    grade.getAllByRole("img").map((point) => point.getAttribute("aria-label")),
  ).toEqual([
    "Version 2, kept and current: 1.95",
    "Version 4, being tried: 2.50",
  ]);
  expect(accuracy.getByText("Objective 60%")).toBeDefined();
  expect(grade.getByText("Objective 1")).toBeDefined();
  // Only the current version's value is labeled on the chart.
  expect(accuracy.getByText("84%")).toBeDefined();
  expect(accuracy.queryByText("70%")).toBeNull();
});

it("marks each verdict with a shape of its own, named in the legend", () => {
  const { container } = render(
    <VersionChart versions={[trying, rolledBack, secondVersion]} />,
  );
  const legend = within(screen.getByRole("list", { name: "Verdicts" }));
  expect(
    legend.getAllByRole("listitem").map((item) => item.textContent),
  ).toEqual(["Kept", "Rolled back", "Being tried"]);
  const accuracy = screen.getByRole("figure", { name: "Held-out accuracy" });
  expect(accuracy.querySelectorAll(".mark-kept .mark-fill")).toHaveLength(1);
  expect(accuracy.querySelectorAll(".mark-rolled_back path")).toHaveLength(1);
  expect(
    accuracy.querySelectorAll(".mark-trying circle.mark-line"),
  ).toHaveLength(1);
  expect(container.querySelectorAll(".chart-objective")).toHaveLength(0);
});

it("shows a point's value and version on hover and on focus", () => {
  chart();
  const accuracy = within(
    screen.getByRole("figure", { name: "Held-out accuracy" }),
  );
  const point = accuracy.getByRole("img", {
    name: "Version 3, rolled back: 70%",
  });
  fireEvent.pointerEnter(point);
  expect(accuracy.getByRole("status").textContent).toBe(
    "70%Version 3, rolled back",
  );
  fireEvent.pointerLeave(point);
  expect(accuracy.queryByRole("status")).toBeNull();
  fireEvent.focus(point);
  expect(accuracy.getByRole("status").textContent).toContain("Version 3");
  fireEvent.blur(point);
  expect(accuracy.queryByRole("status")).toBeNull();
});

it("gives the chart as a table too", () => {
  chart();
  const table = within(
    screen.getByRole("table", {
      name: "Held-out scores by version",
      hidden: true,
    }),
  );
  const rows = table
    .getAllByRole<HTMLTableRowElement>("row", { hidden: true })
    .slice(1)
    .map((row) => Array.from(row.cells, (cell) => cell.textContent));
  expect(rows).toEqual([
    ["Version 2", "Kept, current", "84%", "1.95"],
    ["Version 3", "Rolled back", "70%", "No grade"],
    ["Version 4", "Being tried", "80%", "2.50"],
  ]);
});
