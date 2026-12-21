import { expect, test } from "@playwright/test";
import { agentStandIn } from "../playwright.config";
import { signIn } from "./sign-in";

const RUN = "evaluation-e2e-score";

test("starting an evaluation reaches the agent's service with N and the set", async ({
  page,
  request,
}) => {
  await signIn(page);
  await page.getByRole("link", { name: "Scoreboard" }).click();
  await expect(page.getByRole("heading", { name: "Scoreboard" })).toBeVisible();
  const form = page.getByRole("region", { name: "Start an evaluation" });
  await form.getByLabel("Claims", { exact: true }).selectOption("held_out");
  await form.getByLabel("Only the five tiny claims").check();
  await form.getByLabel("Claim agents at once").fill("5");
  await form.getByRole("button", { name: "Start evaluation" }).click();
  await expect(form.getByRole("status")).toContainText("Started evaluation-");
  await expect
    .poll(async () => {
      const starts = await request.get(`${agentStandIn}/starts`);
      return (await starts.json()) as object[];
    })
    .toContainEqual({
      kind: "evaluation",
      max_concurrency: 5,
      claim_set: "held_out",
      tiny: true,
    });
});

test("an evaluation played out through the API shows on the scoreboard", async ({
  page,
  request,
}) => {
  const created = await request.post("/api/evaluations", {
    data: {
      run_id: RUN,
      max_concurrency: 5,
      model: "openai/gpt-6-luna",
      reasoning_effort: "low",
      config_version: 1,
      claim_set: "held_out",
      tiny: true,
      round_id: null,
    },
  });
  expect(created.ok()).toBe(true);
  const { claim_ids: copies } = (await created.json()) as {
    claim_ids: string[];
  };
  // The handlers approved CLM-1104, CLM-1106 and CLM-1112, referred CLM-1110
  // and declined CLM-1114, which the agent approves over the limit: a miss.
  const answers: [string, number][] = [
    ["approve", 250],
    ["approve", 250],
    ["refer", 0],
    ["approve", 680],
    ["approve", 1200],
  ];
  for (const [index, copy] of copies.entries()) {
    const thread = { thread_id: `e2e-${copy}` };
    const [decision, payout] = answers[index];
    await request.post(`/api/claims/${copy}/start`, { data: thread });
    await request.post(`/api/claims/${copy}/model-calls`, {
      data: {
        run_id: RUN,
        ...thread,
        input_tokens: 900,
        output_tokens: 90,
        cost: 0.01,
      },
    });
    await request.post(`/api/claims/${copy}/work-times`, {
      data: {
        run_id: RUN,
        ...thread,
        started_at: "2026-12-01T09:00:00+00:00",
        finished_at: "2026-12-01T09:00:20+00:00",
      },
    });
    await request.post(`/api/claims/${copy}/decision`, {
      data: {
        decision,
        payout,
        reasons: "Worked in the end-to-end test.",
        policy_section: "Section 5",
      },
    });
  }
  await request.post(`/api/runs/${RUN}/finish`, {
    data: { status: "finished" },
  });

  await signIn(page);

  await page.goto("/#/scoreboard");
  const row = page
    .getByRole("region", { name: "Evaluations" })
    .getByRole("row")
    .filter({ hasText: RUN });
  // The judge stand-in grades the four right decisions B (2.0) and the miss F
  // (0.4), at $0.00002 a call.
  for (const text of [
    "Finished",
    "The held-out set, tiny claims",
    "80%",
    "1.68",
    "$1,200.00",
    "$0.0100",
    "$0.0001",
    "20s",
  ]) {
    await expect(row).toContainText(text);
  }

  await row.getByRole("link", { name: RUN }).click();
  await expect(page.getByRole("heading", { name: RUN })).toBeVisible();
  const claims = page.getByRole("region", {
    name: "Each claim against the handler's decision",
  });
  await expect(claims.getByRole("row")).toHaveCount(6);
  const miss = claims.getByRole("row").filter({ hasText: copies[4] });
  await expect(miss).toHaveClass("miss");
  await expect(miss).toContainText("Decline $0.00");
  await expect(miss).toContainText("Approve $1,200.00");
  await expect(miss).toContainText("Miss");
  await expect(miss).toContainText("F 0.40");
  await expect(claims.locator("tr.miss")).toHaveCount(1);
  const right = claims.getByRole("row").filter({ hasText: copies[0] });
  await expect(right).toContainText("B 2.00");
  await expect(right.getByRole("cell", { name: "Yes" })).toHaveCount(2);
  await expect(miss.getByRole("cell", { name: "No" })).toHaveCount(2);
  const facts = page.locator(".measures");
  await expect(facts).toContainText("Judge's grade1.68");
  await expect(facts).toContainText("Judge's cost$0.0001");

  await miss.getByRole("link", { name: copies[4] }).click();
  await expect(page.getByRole("heading", { name: copies[4] })).toBeVisible();
  await expect(page.getByText(`A copy worked in ${RUN}.`)).toBeVisible();
  await expect(
    page.getByText(
      "Held for sign-off, which counts as finished in an evaluation. Nothing will be paid.",
    ),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: /Sign off/ })).toHaveCount(0);
  await page.getByRole("link", { name: "Back to the evaluation" }).click();
  await expect(page.getByRole("heading", { name: RUN })).toBeVisible();
});
