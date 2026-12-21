import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConfirmDialog } from "./ConfirmDialog";

afterEach(cleanup);

function confirmDialog(onConfirm: () => Promise<unknown>, canConfirm = true) {
  const onClose = vi.fn();
  render(
    <ConfirmDialog
      title="Approve version 3?"
      confirmLabel="Approve"
      onConfirm={onConfirm}
      onClose={onClose}
      canConfirm={canConfirm}
    >
      <p>It will be tried on the evaluation set.</p>
    </ConfirmDialog>,
  );
  return onClose;
}

it("opens as a dialog named by its title, and closes once confirmed", async () => {
  const onConfirm = vi.fn(() => Promise.resolve());
  const onClose = confirmDialog(onConfirm);
  const dialog = screen.getByRole("dialog", { name: "Approve version 3?" });
  expect(
    within(dialog).getByText("It will be tried on the evaluation set."),
  ).toBeDefined();
  fireEvent.click(within(dialog).getByRole("button", { name: "Approve" }));
  await waitFor(() => {
    expect(onClose).toHaveBeenCalled();
  });
  expect(onConfirm).toHaveBeenCalledOnce();
});

it("cancels without confirming", () => {
  const onConfirm = vi.fn(() => Promise.resolve());
  const onClose = confirmDialog(onConfirm);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(onClose).toHaveBeenCalled();
  expect(onConfirm).not.toHaveBeenCalled();
});

it("stays open with the reason when the action is refused", async () => {
  const onClose = confirmDialog(() => Promise.reject(new Error("No.")));
  fireEvent.click(screen.getByRole("button", { name: "Approve" }));
  expect((await screen.findByRole("alert")).textContent).toBe("No.");
  expect(onClose).not.toHaveBeenCalled();
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Approve" }).disabled,
  ).toBe(false);
});

it("says so when something without a message goes wrong", async () => {
  confirmDialog(() => Promise.reject(new Error("")));
  fireEvent.click(screen.getByRole("button", { name: "Approve" }));
  expect((await screen.findByRole("alert")).textContent).toBe(
    "That didn't work. Please try again.",
  );
});

it("can't be confirmed until it's ready", () => {
  confirmDialog(() => Promise.resolve(), false);
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Approve" }).disabled,
  ).toBe(true);
});
