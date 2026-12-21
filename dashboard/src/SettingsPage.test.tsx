import {
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { settings } from "./configuration.testing";
import { SettingsPage } from "./SettingsPage";
import { renderSignedIn } from "./signedIn.testing";
import { marcus, Reply, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

/** The settings the page sent with its PUT. */
function sent(fetchMock: ReturnType<typeof stubApi>) {
  const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
  const body = put?.[1]?.body;
  if (typeof body !== "string") throw new Error("No settings were sent");
  return JSON.parse(body) as typeof settings.values;
}

function row(table: string, setting: string) {
  const found = within(screen.getByRole("table", { name: table }))
    .getAllByRole("row")
    .find((tr) => tr.querySelector("th")?.textContent === setting);
  if (!found) throw new Error(`No row for ${setting}`);
  return within(found);
}

it("shows every setting, who last changed it, and the models allowed", async () => {
  stubApi({ "/api/settings": settings });
  renderSignedIn(<SettingsPage />);
  await screen.findByRole("table", { name: "Payouts" });
  expect(row("Payouts", "Approval limit").getByText("$1,000.00")).toBeDefined();
  expect(row("Payouts", "Approval limit").getByText("As set up")).toBeDefined();
  expect(
    row("Business objectives", "Floor on held-out accuracy").getByText("60%"),
  ).toBeDefined();
  expect(
    row("Noise and tolerance", "Noise on held-out accuracy").getByText(
      "10 percentage points",
    ),
  ).toBeDefined();
  expect(
    row("Noise and tolerance", "Tolerance on cost per claim").getByText("100%"),
  ).toBeDefined();
  const limit = row("Rounds of improvement", "Spending limit for each round");
  expect(limit.getByText("$0.50")).toBeDefined();
  expect(limit.getByText(/^Dana Whitfield, /)).toBeDefined();
  const models = within(
    screen.getByRole("table", { name: "Models the claim agent may use" }),
  );
  expect(models.getByText("GPT-6 Luna")).toBeDefined();
  expect(models.getByText("None, Low, Medium")).toBeDefined();
  expect(models.getByText("$0.50")).toBeDefined();
});

it("changes a setting after confirming it in the dashboard's dialog", async () => {
  const saved = {
    ...settings,
    values: { ...settings.values, approval_limit: 1500 },
  };
  const fetchMock = stubApi({
    "/api/settings": settings,
    "PUT /api/settings": saved,
  });
  renderSignedIn(<SettingsPage />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Change settings" }),
  );
  const save = screen.getByRole<HTMLButtonElement>("button", {
    name: "Save changes",
  });
  expect(save.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Approval limit"), {
    target: { value: "1500" },
  });
  fireEvent.click(save);
  const dialog = within(screen.getByRole("dialog"));
  expect(
    dialog.getByText("Approval limit: $1,000.00 to $1,500.00"),
  ).toBeDefined();
  fireEvent.click(dialog.getByRole("button", { name: "Change the settings" }));
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  expect(row("Payouts", "Approval limit").getByText("$1,500.00")).toBeDefined();
  expect(sent(fetchMock)).toEqual(saved.values);
});

it("enters percentages and keeps the setting as a share", async () => {
  const fetchMock = stubApi({
    "/api/settings": settings,
    "PUT /api/settings": settings,
  });
  renderSignedIn(<SettingsPage />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Change settings" }),
  );
  const floor = screen.getByLabelText<HTMLInputElement>(
    "Floor on held-out accuracy",
  );
  expect(floor.value).toBe("60");
  fireEvent.change(floor, { target: { value: "65" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  fireEvent.click(screen.getByRole("button", { name: "Change the settings" }));
  await waitFor(() => {
    expect(
      fetchMock.mock.calls.some(([, init]) => init?.method === "PUT"),
    ).toBe(true);
  });
  expect(sent(fetchMock).objectives.accuracy).toBeCloseTo(0.65);
});

it("won't save a setting that isn't valid, and can cancel a change", async () => {
  stubApi({ "/api/settings": settings });
  renderSignedIn(<SettingsPage />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Change settings" }),
  );
  fireEvent.change(
    screen.getByLabelText("Claim agents at once in the improver's evaluations"),
    { target: { value: "26" } },
  );
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Save changes" })
      .disabled,
  ).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByRole("button", { name: "Change settings" })).toBeDefined();
  expect(screen.queryByRole("spinbutton")).toBeNull();
});

it("keeps the dialog open with the reason when a change is refused", async () => {
  stubApi({
    "/api/settings": settings,
    "PUT /api/settings": new Reply(403, { detail: "Not allowed." }),
  });
  renderSignedIn(<SettingsPage />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Change settings" }),
  );
  fireEvent.change(screen.getByLabelText("Spending limit for each round"), {
    target: { value: "0.75" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.click(dialog.getByRole("button", { name: "Change the settings" }));
  expect((await dialog.findByRole("alert")).textContent).toBe("Not allowed.");
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("shows a handler who can't change the settings why", async () => {
  stubApi({ "/api/settings": settings });
  renderSignedIn(<SettingsPage />, marcus);
  expect(
    await screen.findByText(
      "You can see the settings, but only a handler who can sign off payouts over the limit can change them, and Marcus Oyelaran can't.",
    ),
  ).toBeDefined();
  await screen.findByRole("table", { name: "Payouts" });
  expect(screen.queryByRole("button", { name: "Change settings" })).toBeNull();
});

it("switches the appearance, and this browser remembers it", async () => {
  stubApi({ "/api/settings": settings });
  renderSignedIn(<SettingsPage />);
  const appearance = within(
    await screen.findByRole("region", { name: "Appearance" }),
  );
  expect(
    appearance.getByLabelText<HTMLInputElement>("The same as this computer")
      .checked,
  ).toBe(true);
  fireEvent.click(appearance.getByLabelText("Dark"));
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(localStorage.getItem("undercover-appearance")).toBe("dark");
  fireEvent.click(appearance.getByLabelText("The same as this computer"));
  expect(document.documentElement.dataset.theme).toBeUndefined();
  expect(localStorage.getItem("undercover-appearance")).toBeNull();
});

it("says so when the settings can't be loaded", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  renderSignedIn(<SettingsPage />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The settings can't be loaded right now. Reload the page to try again.",
  );
});
