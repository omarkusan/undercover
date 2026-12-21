import { expect, test, type APIRequestContext } from "@playwright/test";
import { agentStandIn } from "../playwright.config";
import { asHandler, signIn } from "./sign-in";

// The agent stand-in answers a round's start with this id. The test then plays
// the round through the API, as the improver does.
const ROUND = "round-e2e1";
const SETS = ["evaluation", "held_out", "held_out"];

interface Version {
  number: number;
  instructions: string;
}

/** Record a whole-set evaluation of a version in the round, refer every claim
 * in it, and finish it. */
async function play(
  request: APIRequestContext,
  runId: string,
  claimSet: string,
  version: number,
) {
  const created = await request.post("/api/evaluations", {
    data: {
      run_id: runId,
      max_concurrency: 5,
      model: "openai/gpt-6-luna",
      reasoning_effort: "low",
      config_version: version,
      claim_set: claimSet,
      tiny: false,
      round_id: ROUND,
    },
  });
  expect(created.ok()).toBe(true);
  const { claim_ids: copies } = (await created.json()) as {
    claim_ids: string[];
  };
  for (const copy of copies) {
    await request.post(`/api/claims/${copy}/start`, {
      data: { thread_id: `e2e-${copy}` },
    });
    await request.post(`/api/claims/${copy}/decision`, {
      data: {
        decision: "refer",
        payout: 0,
        reasons: "Referred in the end-to-end test.",
        policy_section: "Section 5",
      },
    });
  }
  await request.post(`/api/runs/${runId}/finish`, {
    data: { status: "finished" },
  });
}

/** A version's three runs in the round, with the stage moving on for each. */
async function evaluate(
  request: APIRequestContext,
  version: number,
  stage: string,
) {
  for (const [index, claimSet] of SETS.entries()) {
    await request.post(`/api/rounds/${ROUND}/stage`, {
      data: { stage, progress: index + 1 },
    });
    await play(
      request,
      `v${String(version)}-${ROUND}-${String(index + 1)}`,
      claimSet,
      version,
    );
  }
}

async function propose(request: APIRequestContext, reason: string) {
  const answer = await request.get("/api/configuration/versions", {
    headers: await asHandler(request),
  });
  const versions = (await answer.json()) as Version[];
  const first = versions.find((version) => version.number === 1);
  const proposed = await request.post(`/api/rounds/${ROUND}/proposal`, {
    data: {
      kind: "change",
      instructions: `${first?.instructions ?? ""}\n- Refer a claim when a receipt is missing.`,
      model: "openai/gpt-6-luna",
      reasoning_effort: "low",
      reason,
    },
  });
  expect(proposed.ok()).toBe(true);
}

async function roundCalls(request: APIRequestContext) {
  const calls = await request.get(`${agentStandIn}/round-calls`);
  return (await calls.json()) as object[];
}

test("Dana starts a round, rejects a change and approves the next, and sees the verdict", async ({
  page,
  request,
}) => {
  await signIn(page);
  await page.getByRole("link", { name: "Improvement" }).click();
  await expect(
    page.getByRole("heading", { name: "Improvement", level: 1 }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "No rounds yet" }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Start a round" }).click();
  const start = page.getByRole("dialog", { name: "Start a round?" });
  await start.getByRole("button", { name: "Start the round" }).click();
  await expect(start).toBeHidden();
  await expect
    .poll(async () => {
      const starts = await request.get(`${agentStandIn}/starts`);
      return (await starts.json()) as object[];
    })
    .toContainEqual({ kind: "round", handler_id: "HND-01" });

  // The improver's service records the round, then version 1's first evaluations.
  const created = await request.post("/api/rounds", {
    data: {
      round_id: ROUND,
      thread_id: `thread-${ROUND}`,
      handler_id: "HND-01",
    },
  });
  expect(created.ok()).toBe(true);
  const open = page.getByRole("region", { name: "Round 1" });
  await expect(open).toContainText("First evaluations");
  await evaluate(request, 1, "first_evaluations");
  await request.post(`/api/rounds/${ROUND}/stage`, {
    data: { stage: "improver", progress: 0 },
  });
  await expect(
    open.getByRole("status").filter({ hasText: "Improver working" }),
  ).toBeVisible();

  await propose(request, "Missing receipts were the commonest mistake.");
  const proposal = page.getByRole("region", {
    name: "The proposed change",
  });
  await expect(proposal).toContainText(
    "Missing receipts were the commonest mistake.",
  );
  await expect(
    proposal.getByRole("table", {
      name: "Changes to the instructions from version 1",
    }),
  ).toContainText("Refer a claim when a receipt is missing.");

  await proposal.getByRole("button", { name: "Reject" }).click();
  const reject = page.getByRole("dialog", { name: "Reject this proposal?" });
  await expect(reject.getByRole("button", { name: "Reject" })).toBeDisabled();
  await reject
    .getByLabel("Why you're rejecting it")
    .fill("Say which section covers receipts.");
  await reject.getByRole("button", { name: "Reject" }).click();
  await expect(reject).toBeHidden();
  await expect
    .poll(() => roundCalls(request))
    .toContainEqual({
      round_id: ROUND,
      call: "decision",
      decision: "reject",
      reason: "Say which section covers receipts.",
      handler_id: "HND-01",
    });

  // The service records the rejection, and the improver proposes again.
  await request.post(`/api/rounds/${ROUND}/decision`, {
    data: {
      decision: "reject",
      reason: "Say which section covers receipts.",
      handler_id: "HND-01",
    },
  });
  await propose(request, "Section 5 covers receipts.");
  await expect(proposal).toContainText("Section 5 covers receipts.");
  await proposal.getByRole("button", { name: "Approve" }).click();
  const approve = page.getByRole("dialog", { name: "Approve this change?" });
  await expect(approve).toContainText("Version 1 stays current");
  await approve.getByRole("button", { name: "Approve" }).click();
  await expect(approve).toBeHidden();
  await expect
    .poll(() => roundCalls(request))
    .toContainEqual({
      round_id: ROUND,
      call: "decision",
      decision: "approve",
      reason: "",
      handler_id: "HND-01",
    });

  await request.post(`/api/rounds/${ROUND}/decision`, {
    data: { decision: "approve", reason: "", handler_id: "HND-01" },
  });
  await evaluate(request, 2, "evaluations");
  const verdict = await request.post(`/api/rounds/${ROUND}/verdict`);
  expect(verdict.ok()).toBe(true);
  await request.post(`/api/rounds/${ROUND}/finish`, {
    data: { status: "finished", why: "the improver finished" },
  });

  // Version 2 refers every claim, as version 1 did, so it misses the
  // objectives as version 1 does.
  const rounds = page.getByRole("table", { name: "Rounds so far" });
  await expect(rounds).toContainText("Finished");
  await expect(rounds).toContainText("Rolled back");
  const detail = page.getByRole("region", { name: "Round 1" });
  await expect(detail).toContainText(
    "It missed the objectives on accuracy and the grade.",
  );
  await expect(detail).toContainText("Section 5 covers receipts.");
  await expect(detail).toContainText("Say which section covers receipts.");
  const evaluations = detail.getByRole("table", {
    name: "The round's evaluations",
  });
  await expect(evaluations.getByRole("row")).toHaveCount(7);
  await expect(evaluations).toContainText(`v2-${ROUND}-3`);
  await page.getByText("The chart as a table").click();
  const chart = page.getByRole("table", { name: "Held-out scores by version" });
  await expect(
    chart.getByRole("row").filter({ hasText: "Version 2" }),
  ).toContainText("Rolled back");
  await expect(
    chart.getByRole("row").filter({ hasText: "Version 1" }),
  ).toContainText("Kept, current");
  await expect(
    page.getByRole("button", { name: "Start a round" }),
  ).toBeEnabled();
});

test("Marcus sees the rounds with the controls disabled, and the reason", async ({
  page,
}) => {
  await signIn(page, "marcus");
  await page.getByRole("link", { name: "Improvement" }).click();
  await expect(
    page.getByText(
      "only a handler who can sign off payouts over the limit can start or stop a round, or approve or reject a proposal, and Marcus Oyelaran can't.",
    ),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Start a round" }),
  ).toBeDisabled();
});
