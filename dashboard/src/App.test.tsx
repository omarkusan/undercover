import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { evaluation, finishedSummary } from "./scoreboard.testing";
import { signInAs } from "./supabase.testing";
import {
  claimRoutes,
  dana,
  fullClaim,
  Reply,
  steps,
  stubApi as stubBackend,
  waitingClaim,
} from "./testing";

/** The backend's answers, with the signed-in handler. */
function stubApi(routes: Record<string, unknown>) {
  return stubBackend({ "/api/me": dana, ...routes });
}

beforeEach(() => {
  signInAs(dana.email);
});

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

it("shows who is signed in, and signs out to the sign-in page", async () => {
  stubApi({ "/api/claims": [waitingClaim] });
  render(<App />);
  expect(await screen.findByText("Dana Whitfield,")).toBeDefined();
  expect(screen.getByText("Senior Claims Handler")).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeDefined();
  expect(screen.queryByRole("link", { name: "Queue" })).toBeNull();
});

it("asks a handler to sign in, and opens the dashboard once they have", async () => {
  signInAs(null);
  stubApi({ "/api/claims": [waitingClaim] });
  render(<App />);
  expect(screen.queryByRole("link", { name: /sign up/i })).toBeNull();
  fireEvent.change(screen.getByLabelText("Email address"), {
    target: { value: dana.email },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "the-password" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(
    await screen.findByRole("heading", { name: "Claims queue" }),
  ).toBeDefined();
});

it("says so when the password is wrong", async () => {
  signInAs(null);
  stubApi({});
  render(<App />);
  fireEvent.change(screen.getByLabelText("Email address"), {
    target: { value: dana.email },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "wrong" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect((await screen.findByRole("alert")).textContent).toBe(
    "That email address and password don't match. Please try again.",
  );
});

it("turns away someone who isn't one of our handlers", async () => {
  signInAs("someone@example.com");
  stubApi({
    "/api/me": new Reply(403, {
      detail: "someone@example.com isn't one of our claims handlers.",
    }),
  });
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "someone@example.com isn't one of our claims handlers.",
  );
  expect(screen.queryByRole("link", { name: "Queue" })).toBeNull();
  expect(screen.getByRole("button", { name: "Sign out" })).toBeDefined();
});

it("says what to do when the backend can't be reached", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The backend can't be reached. Start it with npm run dev, then reload this page.",
  );
});
