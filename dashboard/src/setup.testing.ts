import { vi } from "vitest";

vi.mock("./supabase", () => import("./supabase.testing"));

// jsdom has no modal dialogs, so open and close them as a browser would.
HTMLDialogElement.prototype.showModal = function showModal() {
  this.open = true;
};
HTMLDialogElement.prototype.close = function close() {
  this.open = false;
  this.dispatchEvent(new Event("close"));
};
