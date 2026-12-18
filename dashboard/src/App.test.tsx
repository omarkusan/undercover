import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { evaluation, finishedSummary } from "./scoreboard.testing";
import {
  claimRoutes,
  fullClaim,
  steps,
  stubApi,
  waitingClaim,
} from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

it("opens on the queue", async () => {
  stubApi({ "/api/claims": [waitingClaim] });
  render(<App />);
  expect(
    await screen.findByRole("heading", { name: "Claims queue" }),
  ).toBeDefined();
  const queue = screen.getByRole("link", { name: "Queue" });
  expect(queue.getAttribute("aria-current")).toBe("page");
});

it("follows the address to a claim and to the instructions", async () => {
  stubApi({
    "/api/claims": [waitingClaim],
    "/api/instructions": [
      { name: "claim", title: "Working a claim", text: "You are the agent." },
    ],
    ...claimRoutes(fullClaim, steps),
  });
  render(<App />);
  act(() => {
    window.location.hash = "#/claims/CLM-1002";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  expect(
    await screen.findByRole("heading", { name: "CLM-1002" }),
  ).toBeDefined();
  act(() => {
    window.location.hash = "#/instructions";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  expect(
    await screen.findByRole("heading", { name: "The agent's instructions" }),
  ).toBeDefined();
  const instructions = screen.getByRole("link", { name: "Instructions" });
  expect(instructions.getAttribute("aria-current")).toBe("page");
});

it("follows the address to the scoreboard and an evaluation", async () => {
  stubApi({
    "/api/evaluations": [finishedSummary],
    "/api/evaluations/evaluation-1a2b3c4d": evaluation,
  });
  render(<App />);
  act(() => {
    window.location.hash = "#/scoreboard";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  expect(
    await screen.findByRole("heading", { name: "Scoreboard" }),
  ).toBeDefined();
  const scoreboard = screen.getByRole("link", { name: "Scoreboard" });
  expect(scoreboard.getAttribute("aria-current")).toBe("page");
  act(() => {
    window.location.hash = "#/scoreboard/evaluation-1a2b3c4d";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  expect(
    await screen.findByRole("heading", { name: "evaluation-1a2b3c4d" }),
  ).toBeDefined();
  expect(scoreboard.getAttribute("aria-current")).toBe("page");
});
