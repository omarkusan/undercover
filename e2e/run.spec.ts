import { expect, test } from "@playwright/test";
import { agentStandIn } from "../playwright.config";
import { signIn } from "./sign-in";

const thread = { thread_id: "e2e-run" };

test("starting a dispatch reaches the agent's service with N", async ({
  page,
  request,
}) => {
  await signIn(page);
  const dispatch = page.getByRole("region", { name: "Dispatch" });
  await expect(dispatch.getByLabel("Claim agents at once")).toHaveValue("3");
  await dispatch.getByLabel("Claim agents at once").fill("7");
  await dispatch.getByRole("button", { name: "Start dispatch" }).click();
  await expect(dispatch.getByRole("status")).toContainText("Started dispatch-");
  await expect
    .poll(async () => {
      const starts = await request.get(`${agentStandIn}/starts`);
      return (await starts.json()) as object[];
    })
    .toContainEqual({ kind: "dispatch", max_concurrency: 7 });
});

test("the run panel shows a dispatch's claims as it goes, then its summary", async ({
  page,
  request,
}) => {
  await signIn(page);
  const panel = page.getByRole("region", { name: "The latest dispatch" });
  const created = await request.post("/api/dispatches", {
    data: {
      run_id: "dispatch-e2e-run",
      max_concurrency: 2,
      model: "openai/gpt-6-luna",
      reasoning_effort: "low",
      config_version: 1,
      claim_ids: ["CLM-1004", "CLM-1005"],
    },
  });
  expect(created.ok()).toBe(true);
  await expect(panel).toContainText("Running");
  await expect(panel).toContainText("dispatch-e2e-run");
  const rows = panel.getByRole("row");
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(1)).toContainText("CLM-1004");
  await expect(rows.nth(1)).toContainText("Waiting");

  for (const [claim, decision] of [
    ["CLM-1004", "decline"],
    ["CLM-1005", "refer"],
  ]) {
    await request.post(`/api/claims/${claim}/start`, { data: thread });
    await request.post(`/api/claims/${claim}/model-calls`, {
      data: {
        run_id: "dispatch-e2e-run",
        ...thread,
        input_tokens: 2000,
        output_tokens: 150,
        cost: 0.0125,
      },
    });
    await request.post(`/api/claims/${claim}/work-times`, {
      data: {
        run_id: "dispatch-e2e-run",
        ...thread,
        started_at: "2026-12-01T09:00:00+00:00",
        finished_at: "2026-12-01T09:00:30+00:00",
      },
    });
    await request.post(`/api/claims/${claim}/decision`, {
      data: {
        decision,
        payout: 0,
        reasons: "Worked in the end-to-end test.",
        policy_section: "Section 9",
      },
    });
  }
  await expect(rows.nth(1)).toContainText("Decided");
  await expect(rows.nth(1)).toContainText("Decline");
  await expect(rows.nth(1)).toContainText("30s");
  await expect(rows.nth(2)).toContainText("Refer");
  await expect(panel).not.toContainText("Summary");

  const finished = await request.post("/api/runs/dispatch-e2e-run/finish", {
    data: { status: "finished" },
  });
  expect(finished.ok()).toBe(true);
  await expect(panel).toContainText("Finished");
  await expect(panel).toContainText("0 approved, 1 declined and 1 referred.");
  await expect(panel).toContainText("$0.0250");
  await expect(panel).toContainText(/Agents' time added up\s*1m 00s/);
});
