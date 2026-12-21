import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Diff } from "./Diff";

afterEach(cleanup);

it("shows each changed line with its numbers, and the gaps between", () => {
  render(
    <Diff
      label="Changes"
      lines={[
        { kind: "same", old: 1, new: 1, text: "Keep this." },
        { kind: "removed", old: 2, new: null, text: "Drop this." },
        { kind: "added", old: null, new: 2, text: "Add this." },
        { kind: "added", old: null, new: 3, text: "And this." },
        { kind: "gap", lines: 12 },
        { kind: "gap", lines: 1 },
      ]}
    />,
  );
  const table = within(screen.getByRole("table", { name: "Changes" }));
  const removed = table.getByText("Drop this.").closest("tr");
  expect(removed?.className).toBe("diff-removed");
  expect(within(removed as HTMLElement).getByText("Removed")).toBeDefined();
  expect(removed?.cells[0].textContent).toBe("2");
  expect(removed?.cells[1].textContent).toBe("");
  expect(table.getByText("12 unchanged lines")).toBeDefined();
  expect(table.getByText("1 unchanged line")).toBeDefined();
  expect(screen.getByText("2 lines added, 1 line removed")).toBeDefined();
});

it("says so when the text didn't change", () => {
  render(<Diff label="Changes" lines={[]} />);
  expect(screen.getByText("The text didn't change.")).toBeDefined();
  expect(screen.queryByRole("table")).toBeNull();
});
