import { expect, type APIRequestContext, type Page } from "@playwright/test";
import { authStandIn } from "../playwright.config";

export const PASSWORD = "e2e-password";
export const EMAILS = {
  dana: "dana.whitfield@undercover.example",
  marcus: "marcus.oyelaran@undercover.example",
};
export type HandlerName = keyof typeof EMAILS;

/** Sign in to the dashboard as a handler, through the sign-in page. */
export async function signIn(page: Page, name: HandlerName = "dana") {
  await page.goto("/");
  await page.getByLabel("Email address").fill(EMAILS[name]);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
}

/** The headers of a request from a signed-in handler, for the backend's API. */
export async function asHandler(
  request: APIRequestContext,
  name: HandlerName = "dana",
) {
  const response = await request.post(
    `${authStandIn}/auth/v1/token?grant_type=password`,
    { data: { email: EMAILS[name], password: PASSWORD } },
  );
  const { access_token } = (await response.json()) as { access_token: string };
  return { Authorization: `Bearer ${access_token}` };
}
