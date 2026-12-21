import { expect, test } from "@playwright/test";
import { signIn } from "./sign-in";

test("a senior handler changes a setting through the dialog", async ({
  page,
}) => {
  await signIn(page);
  await page.getByRole("link", { name: "Settings" }).click();
  const rounds = page.getByRole("table", { name: "Rounds of improvement" });
  await expect(rounds).toContainText("$0.50");
  await expect(
    page.getByRole("table", { name: "Models the claim agent may use" }),
  ).toContainText("DeepSeek V4.1 Flash");

  await page.getByRole("button", { name: "Change settings" }).click();
  await page.getByLabel("Spending limit for each round").fill("0.75");
  await page.getByRole("button", { name: "Save changes" }).click();
  const dialog = page.getByRole("dialog", { name: "Change the settings?" });
  await expect(dialog).toContainText(
    "Spending limit for each round: $0.50 to $0.75",
  );
  await dialog.getByRole("button", { name: "Change the settings" }).click();
  await expect(dialog).toBeHidden();
  const spending = rounds
    .getByRole("row")
    .filter({ hasText: "Spending limit for each round" });
  await expect(spending).toContainText("$0.75");
  await expect(spending).toContainText("Dana Whitfield");
});

test("Marcus sees the settings read only, with the reason", async ({
  page,
}) => {
  await signIn(page, "marcus");
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(
    page.getByText(
      "only a handler who can sign off payouts over the limit can change them, and Marcus Oyelaran can't.",
    ),
  ).toBeVisible();
  await expect(page.getByRole("table", { name: "Payouts" })).toContainText(
    "$1,000.00",
  );
  await expect(
    page.getByRole("button", { name: "Change settings" }),
  ).toHaveCount(0);
});

test("the appearance switch changes the page, and is remembered", async ({
  page,
}) => {
  await page.emulateMedia({ colorScheme: "light" });
  await signIn(page);
  await page.getByRole("link", { name: "Settings" }).click();
  const background = () =>
    page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  expect(await background()).toBe("rgb(240, 244, 245)");
  await page.getByLabel("Dark").check();
  expect(await background()).toBe("rgb(4, 35, 46)");
  await page.reload();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  expect(await background()).toBe("rgb(4, 35, 46)");

  await page.emulateMedia({ colorScheme: "dark" });
  await page.getByLabel("Light").check();
  expect(await background()).toBe("rgb(240, 244, 245)");
  await page.getByLabel("The same as this computer").check();
  expect(await background()).toBe("rgb(4, 35, 46)");
});
