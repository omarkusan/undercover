import { expect, test } from "@playwright/test";

const run = "/api/runs/e2e-todos";
const items = [
  { text: "Work CLM-1001: trip delay, $420.00", status: "in_progress" },
  { text: "Check for missed claims", status: "to_do" },
  { text: "Write the summary for the handlers", status: "to_do" },
];

test("the queue shows the agent's to-do list as the run goes", async ({
  page,
  request,
}) => {
  const started = await request.post("/api/runs", {
    data: { run_id: "e2e-todos", max_claims: 1 },
  });
  expect(started.ok()).toBe(true);
  await page.goto("/");
  const panel = page.getByRole("region", { name: "The agent's to-do list" });
  await expect(panel).toContainText("Running");
  await expect(panel).toContainText("Up to 1 claim");
  await expect(panel).toContainText("The agent hasn't written its list yet.");

  await request.put(`${run}/todos`, { data: { todos: items } });
  const rows = panel.getByRole("listitem");
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(0)).toContainText("In progress");
  await expect(panel).toContainText("0 of 3 done");

  const ticked = items.map((item, index) =>
    index === 0 ? { ...item, status: "done" } : item,
  );
  await request.put(`${run}/todos`, { data: { todos: ticked } });
  await expect(rows.nth(0)).toContainText("Done", { timeout: 3000 });
  await expect(panel).toContainText("1 of 3 done");

  const finished = await request.post(`${run}/finish`, {
    data: { status: "finished", summary: "Worked one claim, CLM-1001." },
  });
  expect(finished.ok()).toBe(true);
  await expect(panel).toContainText("Finished");
  await expect(panel).toContainText("Worked one claim, CLM-1001.");
});
