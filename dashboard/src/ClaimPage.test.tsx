import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Claim, Step } from "./api";
import { ClaimPage } from "./ClaimPage";
import { dateTime } from "./format";
import { renderSignedIn } from "./signedIn.testing";
import {
  claimRoutes,
  fullClaim,
  marcus,
  readingStep,
  steps,
  stubApi,
} from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function section(name: string) {
  return within(screen.getByRole("region", { name }));
}

/** The page's title with the claim's status beside it. */
function title() {
  const row = screen.getByRole("heading", { level: 1 }).closest(".page-title");
  if (!(row instanceof HTMLElement)) throw new Error("No title");
  return within(row);
}

it("shows the claim in full with the agent's decision", async () => {
  stubApi(claimRoutes(fullClaim, steps));
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  expect(
    await screen.findByRole("heading", { name: "CLM-1002" }),
  ).toBeDefined();
  expect(title().getByText("Waiting for sign-off")).toBeDefined();
  expect(section("Overview").getByText("Tom Becker")).toBeDefined();
  expect(
    section("The customer's story").getByText(
      "My suitcase never arrived in Prague.",
    ),
  ).toBeDefined();
  expect(section("Items claimed").getByText("Wool suit")).toBeDefined();
  expect(section("Items claimed").getByText("$870.00")).toBeDefined();
  expect(
    section("Documents").getByText(
      "One checked bag, tag NW 771204, not delivered.",
    ),
  ).toBeDefined();

  const decision = section("The agent's decision");
  expect(decision.getByText("Approve")).toBeDefined();
  expect(decision.getByText("$1,150.00", { selector: "dd" })).toBeDefined();
  expect(
    decision.getByText("Section 5, Baggage and Personal Effects"),
  ).toBeDefined();
  expect(decision.getByText(/The bag was lost by the carrier/)).toBeDefined();

  const policy = within(
    await screen.findByRole("region", { name: "Policy POL-2002" }),
  );
  expect(await policy.findByText("Premium")).toBeDefined();
  expect(policy.getByText("Electronics plus")).toBeDefined();
  expect(policy.getByText("Tom Becker")).toBeDefined();
  expect(
    await section("Earlier claims").findByText(
      "Seven hour delay leaving Chicago",
    ),
  ).toBeDefined();
});

it("lists the agent's steps in order and folds long results", async () => {
  stubApi(claimRoutes(fullClaim, steps));
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  const list = await screen.findByRole("list");
  const items = within(list).getAllByRole("listitem");
  expect(items).toHaveLength(3);
  expect(within(items[0]).getByText("Tool call")).toBeDefined();
  expect(items[1].querySelector("details")).not.toBeNull();
  expect(
    within(items[2]).getByText("Approved $1,150.00, waiting for sign-off."),
  ).toBeDefined();
});

it("lists what the agent read, each opening to the section", async () => {
  stubApi(claimRoutes(fullClaim, [...steps, readingStep]));
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  const read = within(
    await screen.findByRole("region", { name: "What the agent read" }),
  );
  const title = await read.findByText(
    "Claims manual, section 9: Repeat claims",
  );
  expect(title.tagName).toBe("SUMMARY");
  expect(
    read.getByText(
      "Before deciding any claim, check the customer's claim history.",
    ),
  ).toBeDefined();
  const reading = within(
    section("The agent's steps").getAllByRole("listitem")[3],
  );
  expect(reading.getByText("Read")).toBeDefined();
  expect(
    reading.getByText("Claims manual, section 9: Repeat claims"),
  ).toBeDefined();
});

const signedOffAt = "2026-11-15T18:05:00+00:00";
const paidAt = "2026-11-15T18:07:00+00:00";
const signedOff: Claim = {
  ...fullClaim,
  status: "in_progress",
  signed_off_by: "HND-01",
  signed_off_at: signedOffAt,
};

it("signs off a payout, and says the agent is picking the claim up", async () => {
  const fetchMock = stubApi({
    ...claimRoutes(fullClaim, steps),
    "POST /api/claims/CLM-1002/sign-off": signedOff,
  });
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Sign off $1,150.00" }),
  );
  const payment = await screen.findByText(/^Signed off by Dana Whitfield on/, {
    selector: ".payment p",
  });
  expect(payment.textContent).toBe(
    `Signed off by Dana Whitfield on ${dateTime(signedOffAt)}.` +
      " The agent is picking the claim back up to pay it.",
  );
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/claims/CLM-1002/sign-off",
    expect.objectContaining({ method: "POST" }),
  );
});

it("tells a handler who can't sign off over the limit why", async () => {
  const fetchMock = stubApi(claimRoutes(fullClaim, steps));
  renderSignedIn(<ClaimPage claimId="CLM-1002" />, marcus);
  expect(
    await screen.findByText(
      "Marcus Oyelaran can't sign off payouts over the limit, so a senior handler needs to sign this one off.",
    ),
  ).toBeDefined();
  expect(screen.queryByRole("button", { name: /Sign off/ })).toBeNull();
  expect(
    fetchMock.mock.calls.some(([path]) => path.endsWith("/sign-off")),
  ).toBe(false);
});

it("shows the payment with who signed it off and when", async () => {
  stubApi(
    claimRoutes(
      { ...signedOff, status: "decided", paid_amount: 1150, paid_at: paidAt },
      steps,
    ),
  );
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  const signOff = await screen.findByText(/^Signed off by Dana Whitfield/, {
    selector: ".payment p",
  });
  expect(signOff.textContent).toBe(
    `Signed off by Dana Whitfield on ${dateTime(signedOffAt)}.`,
  );
  const paid = screen.getByText(/^Paid/, { selector: ".payment p" });
  expect(paid.textContent).toBe(`Paid $1,150.00 on ${dateTime(paidAt)}.`);
});

it("says why a sign-off didn't go through", async () => {
  stubApi(claimRoutes(fullClaim, steps));
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  fireEvent.click(await screen.findByRole("button", { name: /Sign off/ }));
  expect((await screen.findByRole("alert")).textContent).toBe("Not found");
});

it("shows a claim the agent hasn't worked on", async () => {
  const waiting: Claim = {
    ...fullClaim,
    status: "waiting",
    attempts: 0,
    decision: null,
    payout: null,
    reasons: null,
    policy_section: null,
  };
  stubApi({
    ...claimRoutes(waiting, []),
    "/api/customers/CUS-3002/claims": [],
  });
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  expect(
    await screen.findByText("The agent hasn't worked on this claim yet."),
  ).toBeDefined();
  expect(screen.getByText("No steps yet.")).toBeDefined();
  expect(screen.getByText("Nothing yet.")).toBeDefined();
  expect(await screen.findByText("No earlier claims.")).toBeDefined();
});

it("shows a claim the agent is working on", async () => {
  stubApi(
    claimRoutes(
      { ...fullClaim, status: "in_progress", decision: null, payout: null },
      steps,
    ),
  );
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  expect(
    await screen.findByText("The agent is working on this claim."),
  ).toBeDefined();
});

it("shows a payment made without a sign-off", async () => {
  stubApi(
    claimRoutes(
      {
        ...fullClaim,
        status: "decided",
        payout: 420,
        paid_amount: 420,
        paid_at: "2026-11-15T18:05:00+00:00",
      },
      steps,
    ),
  );
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  expect(
    await screen.findByText("$420.00", { selector: ".payment span" }),
  ).toBeDefined();
  expect(screen.queryByText(/Signed off by/)).toBeNull();
});

it("says when a decision has no payment", async () => {
  stubApi(
    claimRoutes(
      { ...fullClaim, status: "decided", decision: "decline", payout: 0 },
      steps,
    ),
  );
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  expect(await screen.findByText("No payment.")).toBeDefined();
});

it("says when an approved claim isn't paid yet", async () => {
  stubApi(claimRoutes({ ...fullClaim, status: "decided", payout: 420 }, steps));
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  expect(await screen.findByText("Not paid yet.")).toBeDefined();
});

it("shows a claim the agent couldn't finish, and what went wrong", async () => {
  const undecided = { decision: null, payout: null, reasons: null };
  const problem: Step = {
    step_id: 4,
    thread_id: "thread-2",
    kind: "problem",
    text: "TimeoutError: too slow. Left for a handler after 2 attempts.",
    created_at: "2026-11-15T18:01:00+00:00",
  };
  stubApi(
    claimRoutes(
      { ...fullClaim, ...undecided, status: "left_for_handler", attempts: 2 },
      [...steps, problem],
    ),
  );
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  expect(
    await screen.findByText(
      "The agent couldn't finish this claim in 2 attempts, so it's left for a handler. Its steps say what went wrong.",
    ),
  ).toBeDefined();
  expect(title().getByText("Left for a handler")).toBeDefined();
  const step = within(section("The agent's steps").getAllByRole("listitem")[3]);
  expect(step.getByText("Problem")).toBeDefined();
  expect(step.getByText(problem.text).className).toContain("problem");
});

it("shows a claim back in the queue after a failed attempt", async () => {
  stubApi(
    claimRoutes(
      { ...fullClaim, status: "waiting", decision: null, payout: null },
      steps,
    ),
  );
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  expect(
    await screen.findByText(
      "The agent's last attempt on this claim failed, so it's back in the queue for another try.",
    ),
  ).toBeDefined();
});

it("says so when the claim can't be loaded", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  renderSignedIn(<ClaimPage claimId="CLM-1002" />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "This claim can't be loaded right now. Check that the backend is running; the page keeps trying.",
  );
});

it("shows a copy held for sign-off, with no sign-off form", async () => {
  const copy = {
    ...fullClaim,
    claim_id: "CLM-1002-E3",
    evaluation_id: "evaluation-1a2b3c4d",
  };
  stubApi(claimRoutes(copy, steps));
  renderSignedIn(<ClaimPage claimId="CLM-1002-E3" />);
  expect(
    await screen.findByText(
      "Held for sign-off, which counts as finished in an evaluation. Nothing will be paid.",
    ),
  ).toBeDefined();
  expect(screen.queryByRole("button", { name: /Sign off/ })).toBeNull();
  const links = screen
    .getAllByRole("link")
    .map((link) => [link.textContent, link.getAttribute("href")]);
  expect(links).toContainEqual([
    "Back to the evaluation",
    "#/scoreboard/evaluation-1a2b3c4d",
  ]);
  expect(links).toContainEqual([
    "evaluation-1a2b3c4d",
    "#/scoreboard/evaluation-1a2b3c4d",
  ]);
  expect(section("Overview").getByText(/A copy worked in/)).toBeDefined();
});
