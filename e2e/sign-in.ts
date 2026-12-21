import { expect, type APIRequestContext, type Page } from "@playwright/test";
import { authStandIn } from "../playwright.config";

export const PASSWORD = "e2e-password";
export const EMAILS = {
  dana: "dana.whitfield@undercover.example",
  marcus: "marcus.oyelaran@undercover.example",
};
export type HandlerName = keyof typeof EMAILS;
const NAMES: Record<HandlerName, string> = {
  dana: "Dana Whitfield",
  marcus: "Marcus Oyelaran",
};

/** The signed-in handler's profile button, which opens their menu. */
export function profile(page: Page, name: HandlerName = "dana") {
  return page.getByRole("button", { name: NAMES[name] });
}

/** Sign in to the dashboard as a handler, through the sign-in page. */
export async function signIn(page: Page, name: HandlerName = "dana") {
  await page.goto("/");
  await page.getByLabel("Email address").fill(EMAILS[name]);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(profile(page, name)).toBeVisible();
}

/** Open the Settings page from the handler's profile menu. */
export async function openSettings(page: Page, name: HandlerName = "dana") {
  await profile(page, name).click();
  await page.getByRole("link", { name: "Settings" }).click();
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
