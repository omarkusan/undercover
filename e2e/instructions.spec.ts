import { expect, test } from "@playwright/test";
import { signIn } from "./sign-in";

test("the instructions are shown read only", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Instructions" }).click();
  await expect(page.getByRole("heading", { level: 2 })).toHaveText([
    "Working a claim",
  ]);
  await expect(page.getByText("Running the queue")).toHaveCount(0);
  const claim = page.getByRole("region", { name: "Working a claim" });
  await expect(claim).toContainText("You are the UnderCover Agent.");
  await expect(claim).toContainText("- Section 7: Interpretation notes");
  await expect(claim).not.toContainText("We start with the eligible amount");
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(page.locator("input, textarea, [contenteditable]")).toHaveCount(
    0,
  );
});
