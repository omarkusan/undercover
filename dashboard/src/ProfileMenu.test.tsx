import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ProfileMenu } from "./ProfileMenu";
import { dana, marcus } from "./testing";

afterEach(cleanup);

function open(name = "Dana Whitfield") {
  const button = screen.getByRole("button", { name });
  fireEvent.click(button);
  return button;
}

it("opens to who is signed in, the settings and signing out", () => {
  render(<ProfileMenu handler={dana} current={false} />);
  const button = screen.getByRole("button", { name: "Dana Whitfield" });
  expect(button.getAttribute("aria-expanded")).toBe("false");
  expect(screen.queryByRole("link", { name: "Settings" })).toBeNull();

  fireEvent.click(button);
  expect(button.getAttribute("aria-expanded")).toBe("true");
  const menu = document.getElementById(
    button.getAttribute("aria-controls") ?? "",
  );
  expect(menu?.textContent).toContain("Senior Claims Handler");
  expect(menu?.textContent).toContain("dana.whitfield@undercover.example");
  expect(menu?.textContent).toContain("Can sign off payouts over the limit");
  const settings = screen.getByRole("link", { name: "Settings" });
  expect(settings.getAttribute("href")).toBe("#/settings");
  expect(settings.getAttribute("aria-current")).toBeNull();
  expect(screen.getByRole("button", { name: "Sign out" })).toBeDefined();

  fireEvent.click(button);
  expect(button.getAttribute("aria-expanded")).toBe("false");
});

it("says when the handler can't sign off over the limit", () => {
  render(<ProfileMenu handler={marcus} current={false} />);
  open("Marcus Oyelaran");
  expect(
    screen.getByText("Can't sign off payouts over the limit"),
  ).toBeDefined();
});

it("marks the settings as the page you're on", () => {
  render(<ProfileMenu handler={dana} current />);
  const button = open();
  expect(button.className).toContain("current");
  expect(
    screen.getByRole("link", { name: "Settings" }).getAttribute("aria-current"),
  ).toBe("page");
});

it("closes once the settings are chosen", () => {
  render(<ProfileMenu handler={dana} current={false} />);
  const button = open();
  fireEvent.click(screen.getByRole("link", { name: "Settings" }));
  expect(button.getAttribute("aria-expanded")).toBe("false");
});

it("closes on Escape, back on its button", () => {
  render(<ProfileMenu handler={dana} current={false} />);
  const button = open();
  fireEvent.keyDown(document, { key: "Tab" });
  expect(button.getAttribute("aria-expanded")).toBe("true");
  fireEvent.keyDown(document, { key: "Escape" });
  expect(button.getAttribute("aria-expanded")).toBe("false");
  expect(document.activeElement).toBe(button);
});

it("closes on a click outside it, and not on one inside", () => {
  render(
    <>
      <ProfileMenu handler={dana} current={false} />
      <p>Elsewhere</p>
    </>,
  );
  const button = open();
  fireEvent.pointerDown(screen.getByText("dana.whitfield@undercover.example"));
  expect(button.getAttribute("aria-expanded")).toBe("true");
  fireEvent.pointerDown(screen.getByText("Elsewhere"));
  expect(button.getAttribute("aria-expanded")).toBe("false");
});

it("closes when the focus moves away from it", () => {
  render(
    <>
      <ProfileMenu handler={dana} current={false} />
      <a href="#/">Elsewhere</a>
    </>,
  );
  const button = open();
  const settings = screen.getByRole("link", { name: "Settings" });
  fireEvent.focusOut(button, { relatedTarget: settings });
  expect(button.getAttribute("aria-expanded")).toBe("true");
  fireEvent.focusOut(settings, {
    relatedTarget: screen.getByRole("link", { name: "Elsewhere" }),
  });
  expect(button.getAttribute("aria-expanded")).toBe("false");
});
