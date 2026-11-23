import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { InstructionsPage } from "./InstructionsPage";
import { stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows each part's instructions under its title, read only", async () => {
  stubApi({
    "/api/instructions": [
      { name: "queue", title: "Running the queue", text: "Work the queue." },
      {
        name: "claim",
        title: "Working a claim",
        text: "You are the UnderCover Agent.\n\n## What you can look up",
      },
    ],
  });
  render(<InstructionsPage />);
  const claim = within(
    await screen.findByRole("region", { name: "Working a claim" }),
  );
  expect(
    claim.getByText(/You are the UnderCover Agent\./).textContent,
  ).toContain("## What you can look up");
  const headings = screen.getAllByRole("heading", { level: 2 });
  expect(headings.map((heading) => heading.textContent)).toEqual([
    "Running the queue",
    "Working a claim",
  ]);
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});

it("says so when the instructions can't be loaded", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  render(<InstructionsPage />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The instructions can't be loaded right now.",
  );
});
