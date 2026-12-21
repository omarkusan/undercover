import {
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Round } from "./api";
import {
  firstRecipe,
  firstVersion,
  rolledBack,
  secondVersion,
  settings,
} from "./configuration.testing";
import {
  evaluatingRound,
  keptDetail,
  keptRound,
  recipeRound,
  stoppedRound,
  waitingRound,
} from "./improvement.testing";
import { ImprovementPage } from "./ImprovementPage";
import { renderSignedIn } from "./signedIn.testing";
import { marcus, Reply, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const secondRecipe = {
  ...firstRecipe,
  number: 2,
  recipe: "1. Read the results.\n2. Propose one change.",
  reason: "a shorter recipe wastes fewer calls",
  proposed_by: "the improver",
  approved_by: "Dana Whitfield",
  round_id: keptRound.round_id,
  diff: [
    {
      kind: "removed" as const,
      old: 1,
      new: null,
      text: "1. Call read_results.",
    },
    { kind: "added" as const, old: null, new: 1, text: "1. Read the results." },
  ],
};

const supersededFirst = { ...firstVersion, current: false };

/** The backend's answers for the page, with the rounds given. */
function stubPage(rounds: Round[], routes: Record<string, unknown> = {}) {
  return stubApi({
    "/api/rounds": rounds,
    "/api/configuration/versions": [rolledBack, secondVersion, supersededFirst],
    "/api/recipes": [secondRecipe, { ...firstRecipe, current: false }],
    "/api/settings": settings,
    ...Object.fromEntries(
      rounds.map((round) => [
        `/api/rounds/${round.round_id}`,
        { ...round, evaluations: [] },
      ]),
    ),
    ...routes,
  });
}

/** The body of the POST the page sent to a path. */
function posted(fetchMock: ReturnType<typeof stubApi>, path: string) {
  const call = fetchMock.mock.calls.find(
    ([sentTo, init]) => sentTo === path && init?.method === "POST",
  );
  const body = call?.[1]?.body;
  if (typeof body !== "string")
    throw new Error(`Nothing was posted to ${path}`);
  return JSON.parse(body) as unknown;
}

function region(name: string) {
  return within(screen.getByRole("region", { name }));
}

/** Where the open round has got to, which the page announces as it changes. */
function stageOf(open: ReturnType<typeof region>) {
  const found = open
    .getAllByRole("status")
    .find((status) => status.classList.contains("stage"));
  if (!found) throw new Error("No stage shown");
  return found.textContent;
}

it("says there are no rounds yet, and starts one after confirming", async () => {
  const fetchMock = stubPage([], {
    "POST /api/rounds/start": { round_id: "round-new" },
  });
  renderSignedIn(<ImprovementPage />);
  expect(
    await screen.findByRole("heading", { name: "No rounds yet" }),
  ).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Start a round" }));
  const dialog = within(screen.getByRole("dialog", { name: "Start a round?" }));
  await dialog.findByText(/up to \$0\.50 on the improver/);
  fireEvent.click(dialog.getByRole("button", { name: "Start the round" }));
  await waitFor(() => {
    expect(posted(fetchMock, "/api/rounds/start")).toEqual({});
  });
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

it("keeps the dialog open with the reason when the start is refused", async () => {
  stubPage([], {
    "POST /api/rounds/start": new Reply(409, {
      detail:
        "evaluation-1 is running. Another dispatch, evaluation or round can start when it ends.",
    }),
  });
  renderSignedIn(<ImprovementPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Start a round" }));
  const dialog = within(screen.getByRole("dialog", { name: "Start a round?" }));
  fireEvent.click(dialog.getByRole("button", { name: "Start the round" }));
  expect((await dialog.findByRole("alert")).textContent).toContain(
    "evaluation-1 is running.",
  );
});

it("shows a change waiting, with its reason, the model change and the diff", async () => {
  stubPage([waitingRound, keptRound]);
  renderSignedIn(<ImprovementPage />);
  const proposal = within(
    await screen.findByRole("region", { name: "The proposed change" }),
  );
  expect(
    proposal.getByText("Missing receipts were the commonest mistake."),
  ).toBeDefined();
  expect(proposal.getByText("low → medium")).toBeDefined();
  expect(proposal.getByText("(no change)")).toBeDefined();
  const diff = within(
    proposal.getByRole("table", {
      name: "Changes to the instructions from version 2",
    }),
  );
  expect(
    diff.getByText("Refer a claim with a missing receipt.").closest("tr")
      ?.className,
  ).toBe("diff-added");
  const open = region("Round 3");
  expect(stageOf(open)).toBe("Change waiting for approval");
  expect(open.getByText("$0.1200 of $0.50")).toBeDefined();
  expect(screen.getByRole("button", { name: "Stop round 3" })).toBeDefined();
  const [openRow, keptRow] = within(
    screen.getByRole("table", { name: "Rounds so far" }),
  )
    .getAllByRole("row")
    .slice(1);
  expect(within(openRow).getAllByText("Not yet")).toHaveLength(2);
  // The open round has its panel above, so the round shown below is round 1.
  expect(keptRow.getAttribute("aria-current")).toBe("true");
  expect(screen.getByRole("region", { name: "Round 1" })).toBeDefined();
});

it("approves a change after confirming", async () => {
  const fetchMock = stubPage([waitingRound], {
    "POST /api/rounds/round-9c0d1e2f/approve": { round_id: "round-9c0d1e2f" },
  });
  renderSignedIn(<ImprovementPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
  const dialog = within(
    screen.getByRole("dialog", { name: "Approve this change?" }),
  );
  expect(
    dialog.getByText(/Version 2 stays current unless our rule/),
  ).toBeDefined();
  fireEvent.click(dialog.getByRole("button", { name: "Approve" }));
  await waitFor(() => {
    expect(posted(fetchMock, "/api/rounds/round-9c0d1e2f/approve")).toEqual({});
  });
});

it("rejects a change only with a reason, which it sends", async () => {
  const fetchMock = stubPage([waitingRound], {
    "POST /api/rounds/round-9c0d1e2f/reject": { round_id: "round-9c0d1e2f" },
  });
  renderSignedIn(<ImprovementPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Reject" }));
  const dialog = within(
    screen.getByRole("dialog", { name: "Reject this proposal?" }),
  );
  const reject = dialog.getByRole<HTMLButtonElement>("button", {
    name: "Reject",
  });
  expect(reject.disabled).toBe(true);
  fireEvent.change(dialog.getByLabelText("Why you're rejecting it"), {
    target: { value: "  Say which section covers receipts.  " },
  });
  expect(reject.disabled).toBe(false);
  fireEvent.click(reject);
  await waitFor(() => {
    expect(posted(fetchMock, "/api/rounds/round-9c0d1e2f/reject")).toEqual({
      reason: "Say which section covers receipts.",
    });
  });
});

it("says a change outside the models allowed can't be approved", async () => {
  const proposal = waitingRound.proposal;
  if (proposal?.kind !== "change") throw new Error("Not a change");
  stubPage([
    {
      ...waitingRound,
      proposal: { ...proposal, model: "openai/gpt-7", allowed: false },
    },
  ]);
  renderSignedIn(<ImprovementPage />);
  expect(
    await screen.findByText(
      "openai/gpt-7 at Medium isn't one of the models allowed, so it can't be approved.",
    ),
  ).toBeDefined();
});

it("shows a recipe waiting, with its diff, and approves it after confirming", async () => {
  const fetchMock = stubPage([recipeRound], {
    "POST /api/rounds/round-9c0d1e2f/approve": { round_id: "round-9c0d1e2f" },
  });
  renderSignedIn(<ImprovementPage />);
  const proposal = within(
    await screen.findByRole("region", { name: "The proposed recipe" }),
  );
  expect(
    proposal.getByText("A shorter recipe wastes fewer calls."),
  ).toBeDefined();
  expect(
    proposal.getByRole("table", { name: "Changes to recipe version 1" }),
  ).toBeDefined();
  expect(stageOf(region("Round 3"))).toBe("Recipe waiting for approval");
  fireEvent.click(proposal.getByRole("button", { name: "Approve" }));
  const dialog = within(
    screen.getByRole("dialog", { name: "Approve this recipe?" }),
  );
  expect(dialog.getByText(/the next round follows it/)).toBeDefined();
  fireEvent.click(dialog.getByRole("button", { name: "Approve" }));
  await waitFor(() => {
    expect(posted(fetchMock, "/api/rounds/round-9c0d1e2f/approve")).toEqual({});
  });
});

it("shows an evaluation's progress and stops the round after confirming", async () => {
  const fetchMock = stubPage([evaluatingRound], {
    "POST /api/rounds/round-9c0d1e2f/stop": {
      ...evaluatingRound,
      status: "stopped",
    },
  });
  renderSignedIn(<ImprovementPage />);
  const open = within(await screen.findByRole("region", { name: "Round 3" }));
  expect(stageOf(open)).toBe("Evaluations, 2 of 3");
  const meter = open.getByRole("meter", { name: "Evaluations run" });
  expect(meter.getAttribute("value")).toBe("2");
  fireEvent.click(screen.getByRole("button", { name: "Stop round 3" }));
  const dialog = within(screen.getByRole("dialog", { name: "Stop round 3?" }));
  expect(dialog.getByText(/so version 2 stays current/)).toBeDefined();
  fireEvent.click(dialog.getByRole("button", { name: "Stop the round" }));
  await waitFor(() => {
    expect(posted(fetchMock, "/api/rounds/round-9c0d1e2f/stop")).toEqual({});
  });
});

it("shows Marcus the rounds with every control disabled, and why", async () => {
  stubPage([waitingRound]);
  renderSignedIn(<ImprovementPage />, marcus);
  await screen.findByRole("region", { name: "The proposed change" });
  expect(
    screen.getByText(
      /only a handler who can sign off payouts over the limit can start or stop a round, or approve or reject a proposal, and Marcus Oyelaran can't\./,
    ),
  ).toBeDefined();
  for (const name of ["Stop round 3", "Approve", "Reject"]) {
    expect(
      screen.getByRole<HTMLButtonElement>("button", { name }).disabled,
    ).toBe(true);
  }
});

it("lists the rounds so far, with their held-out scores and verdicts", async () => {
  stubPage([stoppedRound, keptRound]);
  renderSignedIn(<ImprovementPage />);
  const table = within(
    await screen.findByRole("table", { name: "Rounds so far" }),
  );
  const rows = table.getAllByRole<HTMLTableRowElement>("row").slice(1);
  expect(rows.map((row) => row.cells[0].textContent)).toEqual([
    "Round 2",
    "Round 1",
  ]);
  const stopped = within(rows[0]);
  expect(stopped.getByText("Stopped")).toBeDefined();
  expect(stopped.getAllByText("None")).toHaveLength(3);
  expect(stopped.getByText("No version tried")).toBeDefined();
  const kept = within(rows[1]);
  expect(kept.getByText("72% → 84%")).toBeDefined();
  expect(kept.getByText("1.60 → 1.95")).toBeDefined();
  expect(kept.getByText("Kept")).toBeDefined();
  expect(kept.getByText("$0.3100")).toBeDefined();
  expect(rows[0].getAttribute("aria-current")).toBe("true");
});

it("shows a round in full: its reason, verdict, decisions and evaluations", async () => {
  stubPage([stoppedRound, keptRound], {
    "/api/rounds/round-1a2b3c4d": keptDetail,
  });
  renderSignedIn(<ImprovementPage selected="round-1a2b3c4d" />);
  const detail = within(await screen.findByRole("region", { name: "Round 1" }));
  expect(
    detail.getByText("Most misses approved claims with missing receipts."),
  ).toBeDefined();
  expect(detail.getByText("Model tried").nextElementSibling?.textContent).toBe(
    "openai/gpt-6-luna, medium effort",
  );
  expect(
    detail.getByText("Accuracy and the grade improved by more than the noise."),
  ).toBeDefined();
  const scores = within(
    detail.getByRole("table", {
      name: "Held-out scores before and after round 1",
    }),
  );
  expect(scores.getByText("72%")).toBeDefined();
  expect(scores.getByText("84%")).toBeDefined();
  expect(
    detail.getByText("“Say which section covers receipts.”"),
  ).toBeDefined();
  expect(detail.getByText("Rejected")).toBeDefined();
  expect(detail.getByText("Approved")).toBeDefined();
  const evaluations = within(
    await detail.findByRole("table", { name: "The round's evaluations" }),
  );
  const link = evaluations.getByRole("link", {
    name: "evaluation-v2-held-out",
  });
  expect(link.getAttribute("href")).toBe("#/scoreboard/evaluation-v2-held-out");
  expect(evaluations.getAllByText("The held-out set")).toHaveLength(2);
  expect(evaluations.getAllByText("Running")).toHaveLength(3);
  const tried = detail.getByRole("link", { name: "Version 2" });
  expect(tried.getAttribute("href")).toBe("#/configuration/2");
});

it("says a round with no decisions or evaluations has none yet", async () => {
  stubPage([stoppedRound]);
  renderSignedIn(<ImprovementPage />);
  const detail = within(await screen.findByRole("region", { name: "Round 2" }));
  expect(
    detail.getByText("No handler has approved or rejected anything yet."),
  ).toBeDefined();
  expect(await detail.findByText("No evaluations yet.")).toBeDefined();
  expect(
    detail.getByText("The round was stopped before its verdict."),
  ).toBeDefined();
});

it("shows the recipe's versions, the current one open, with their diffs", async () => {
  stubPage([keptRound]);
  renderSignedIn(<ImprovementPage />);
  const recipes = within(
    await screen.findByRole("region", { name: "The improver's recipe" }),
  );
  const details = recipes.getAllByRole("group");
  expect(details).toHaveLength(2);
  expect(details[0].hasAttribute("open")).toBe(true);
  expect(details[1].hasAttribute("open")).toBe(false);
  expect(recipes.getByText("Current")).toBeDefined();
  expect(recipes.getByText(/approved by Dana Whitfield/)).toBeDefined();
  expect(recipes.getByText(/from the claims team/)).toBeDefined();
  expect(
    recipes.getByText("A shorter recipe wastes fewer calls"),
  ).toBeDefined();
  expect(
    recipes.getByRole("table", { name: "Changes in recipe version 2" }),
  ).toBeDefined();
  expect(within(details[1]).getByText(/1\. Call read_results\./).tagName).toBe(
    "PRE",
  );
});

it("says so when the rounds can't be loaded", async () => {
  stubPage([], { "/api/rounds": new Reply(500, { detail: "Down" }) });
  renderSignedIn(<ImprovementPage />);
  expect(
    await screen.findByText(
      "The rounds can't be loaded right now. The page keeps trying.",
    ),
  ).toBeDefined();
});
