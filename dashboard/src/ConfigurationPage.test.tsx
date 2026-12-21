import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConfigurationPage } from "./ConfigurationPage";
import {
  firstVersion,
  rolledBack,
  secondVersion,
} from "./configuration.testing";
import { renderSignedIn } from "./signedIn.testing";
import { stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// Version 1 once version 2 has taken over from it.
const supersededFirst = { ...firstVersion, current: false };

function region(name: string) {
  return within(screen.getByRole("region", { name }));
}

it("shows version 1, with no scores yet, as the only version", async () => {
  stubApi({ "/api/configuration/versions": [firstVersion] });
  renderSignedIn(<ConfigurationPage />);
  expect(
    await screen.findByRole("heading", { name: "Configuration", level: 1 }),
  ).toBeDefined();
  const current = region("The current version");
  expect(current.getByText("openai/gpt-6-luna")).toBeDefined();
  expect(current.getByText("Low")).toBeDefined();
  expect(current.getAllByText("No scores yet")).toHaveLength(2);
  expect(screen.getByText(/Only version 1 so far/)).toBeDefined();
  expect(
    region("Version 1").getByText(
      "The first version, set up when the records were seeded.",
    ),
  ).toBeDefined();
});

it("lists every version with its status and held-out scores", async () => {
  stubApi({
    "/api/configuration/versions": [rolledBack, secondVersion, supersededFirst],
  });
  renderSignedIn(<ConfigurationPage />);
  await screen.findByRole("region", { name: "Versions" });
  const table = within(region("Versions").getByRole("table"));
  const rows = table.getAllByRole<HTMLTableRowElement>("row").slice(1);
  expect(rows.map((row) => row.cells[0].textContent)).toEqual([
    "Version 3",
    "Version 2",
    "Version 1",
  ]);
  expect(within(rows[0]).getByText("Rolled back")).toBeDefined();
  expect(within(rows[0]).getByText("No grade")).toBeDefined();
  expect(within(rows[1]).getByText("Current")).toBeDefined();
  expect(within(rows[1]).getByText("84%")).toBeDefined();
  expect(within(rows[1]).getByText("1.95")).toBeDefined();
  expect(within(rows[2]).getByText("Kept")).toBeDefined();
  expect(region("The current version").getByText("84%")).toBeDefined();
});

it("shows what a version changed from the one before", async () => {
  stubApi({
    "/api/configuration/versions": [secondVersion, supersededFirst],
  });
  renderSignedIn(<ConfigurationPage />);
  const detail = within(
    await screen.findByRole("region", { name: "Version 2" }),
  );
  expect(detail.getByText("Dana Whitfield")).toBeDefined();
  expect(
    detail.getByText("Most misses approved claims with missing receipts."),
  ).toBeDefined();
  expect(detail.getByText("low → medium")).toBeDefined();
  expect(detail.getByText("(no change)")).toBeDefined();
  const diff = within(
    detail.getByRole("table", {
      name: "Changes to the instructions in version 2",
    }),
  );
  expect(
    diff.getByText("Refer a claim with a missing receipt.").closest("tr")
      ?.className,
  ).toBe("diff-added");
  expect(diff.getByText("1 unchanged line")).toBeDefined();
  expect(detail.getByText("1 line added, 0 lines removed")).toBeDefined();
  expect(
    detail.getByRole("link", { name: "round-1a2b3c4d" }).getAttribute("href"),
  ).toBe("#/improvement/round-1a2b3c4d");
});

it("opens a version from its link, and its instructions as the agent gets them", async () => {
  const fetchMock = stubApi({
    "/api/configuration/versions": [secondVersion, supersededFirst],
    "/api/configuration/versions/1/agent": {
      ...firstVersion,
      instructions: "You decide one claim. The contents of the wording.",
    },
  });
  renderSignedIn(<ConfigurationPage selected={1} />);
  const detail = await screen.findByRole("region", { name: "Version 1" });
  expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/1/agent"))).toBe(
    false,
  );
  const details = detail.querySelector("details");
  if (!details) throw new Error("No instructions to open");
  details.open = true;
  fireEvent(details, new Event("toggle"));
  expect(
    await within(detail).findByText(
      "You decide one claim. The contents of the wording.",
    ),
  ).toBeDefined();
});

it("says so when the versions can't be loaded", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  renderSignedIn(<ConfigurationPage />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The versions can't be loaded right now. The page keeps trying.",
  );
});
