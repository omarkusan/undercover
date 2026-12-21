import { expect, test } from "@playwright/test";
import { asHandler, EMAILS, signIn } from "./sign-in";

test("a handler signs in and out, and nothing shows until they sign in", async ({
  page,
}) => {
  await page.goto("/#/scoreboard");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Scoreboard" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: /sign up/i })).toHaveCount(0);

  await page.getByLabel("Email address").fill(EMAILS.dana);
  await page.getByLabel("Password").fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toHaveText(
    "That email address and password don't match. Please try again.",
  );

  await signIn(page);
  await expect(page.getByRole("banner")).toContainText(
    "Dana Whitfield, Senior Claims Handler",
  );
  await page.reload();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("a handler who can't sign off over the limit is told why, and refused", async ({
  page,
  request,
}) => {
  const claim = "/api/claims/CLM-1008";
  await request.post(`${claim}/start`, { data: { thread_id: "e2e-marcus" } });
  const decided = await request.post(`${claim}/decision`, {
    data: {
      decision: "approve",
      payout: 1800,
      reasons: "Covered.",
      policy_section: "Section 2, Trip Cancellation",
    },
  });
  expect(decided.ok()).toBe(true);

  await signIn(page, "marcus");
  await page.goto("/#/claims/CLM-1008");
  const decision = page.getByRole("region", { name: "The agent's decision" });
  await expect(decision).toContainText(
    "Marcus Oyelaran can't sign off payouts over the limit, so a senior handler needs to sign this one off.",
  );
  await expect(decision.getByRole("button", { name: /Sign off/ })).toHaveCount(
    0,
  );

  const refused = await request.post(`${claim}/sign-off`, {
    headers: await asHandler(request, "marcus"),
  });
  expect(refused.status()).toBe(403);
  const unsigned = await request.post(`${claim}/sign-off`);
  expect(unsigned.status()).toBe(401);
  const claimNow = await request.get(claim);
  expect(((await claimNow.json()) as { status: string }).status).toBe(
    "waiting_for_sign_off",
  );
});
