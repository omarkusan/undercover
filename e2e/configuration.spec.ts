import { expect, test } from "@playwright/test";
import { signIn } from "./sign-in";

test("the configuration shows version 1, read only, with its instructions", async ({
  page,
}) => {
  await signIn(page);
  await page.getByRole("link", { name: "Configuration" }).click();
  await expect(
    page.getByRole("heading", { name: "Configuration", level: 1 }),
  ).toBeVisible();
  const current = page.getByRole("region", { name: "The current version" });
  await expect(current).toContainText("openai/gpt-6-luna");
  await expect(current).toContainText("Low");
  await expect(current).toContainText("No scores yet");

  const versions = page.getByRole("region", { name: "Versions" });
  await expect(versions.getByRole("row")).toHaveCount(2);
  await expect(versions).toContainText("Current");

  const detail = page.getByRole("region", { name: "Version 1" });
  await expect(detail).toContainText("The claim agent as it was built.");
  await expect(detail).toContainText("The claims team");
  await detail
    .getByText("The instructions as the claim agent receives them")
    .click();
  const instructions = detail.locator("pre.instructions");
  await expect(instructions).toContainText("You are the UnderCover Agent.");
  await expect(instructions).toContainText("- Section 7: Interpretation notes");
  await expect(page.locator("input, textarea, [contenteditable]")).toHaveCount(
    0,
  );
});
