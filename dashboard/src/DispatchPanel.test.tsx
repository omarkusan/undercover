import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DispatchPanel } from "./DispatchPanel";
import { Reply, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const START = "POST /api/dispatches/start";

function field() {
  return screen.getByLabelText<HTMLInputElement>("Claim agents at once");
}

function button() {
  return screen.getByRole<HTMLButtonElement>("button", {
    name: "Start dispatch",
  });
}

it("starts with 3 claim agents and sends the number chosen", async () => {
  const fetchMock = stubApi({ [START]: { run_id: "dispatch-1a2b3c4d" } });
  render(<DispatchPanel />);
  expect(field().value).toBe("3");
  expect(field().min).toBe("1");
  expect(field().max).toBe("25");
  fireEvent.change(field(), { target: { value: "7" } });
  fireEvent.click(button());
  expect((await screen.findByRole("status")).textContent).toBe(
    "Started dispatch-1a2b3c4d.",
  );
  const [path, init] = fetchMock.mock.calls[0];
  expect(path).toBe("/api/dispatches/start");
  expect(init?.body).toBe(JSON.stringify({ max_concurrency: 7 }));
});

it("allows only 1 to 25 claim agents", () => {
  stubApi({});
  render(<DispatchPanel />);
  for (const value of ["0", "26", "2.5", ""]) {
    fireEvent.change(field(), { target: { value } });
    expect(button().disabled).toBe(true);
  }
  for (const value of ["1", "25"]) {
    fireEvent.change(field(), { target: { value } });
    expect(button().disabled).toBe(false);
  }
});

it("shows a refusal while another run is going", async () => {
  const detail =
    "dispatch-1a2b3c4d is running. Another dispatch, evaluation or round can start when it ends.";
  stubApi({ [START]: new Reply(409, { detail }) });
  render(<DispatchPanel />);
  fireEvent.click(button());
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  await waitFor(() => {
    expect(button().disabled).toBe(false);
  });
});

it("says so when the agent's service isn't running", async () => {
  const detail =
    "The agent's service isn't running, so the dispatch can't start. Start it with npm run dev.";
  stubApi({ [START]: new Reply(503, { detail }) });
  render(<DispatchPanel />);
  fireEvent.click(button());
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("status")).toBeNull();
});
