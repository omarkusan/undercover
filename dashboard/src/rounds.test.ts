import { expect, it } from "vitest";
import type { Round, RoundStage } from "./api";
import { keptRound } from "./improvement.testing";
import { isOpen, stage, verdict } from "./rounds";

function at(stageName: RoundStage, values: Partial<Round> = {}): Round {
  return { ...keptRound, stage: stageName, ...values };
}

it.each([
  [at("first_evaluations", { progress: 2 }), "First evaluations, 2 of 3"],
  [at("first_evaluations", { progress: null }), "First evaluations"],
  [at("improver"), "Improver working"],
  [at("change_waiting"), "Change waiting for approval"],
  [at("evaluations", { progress: 1 }), "Evaluations, 1 of 3"],
  [at("verdict"), "Verdict: version 2 kept"],
  [at("verdict", { kept: false }), "Verdict: version 2 rolled back"],
  [at("recipe_waiting"), "Recipe waiting for approval"],
  [at("finished"), "Finished"],
  [at("stopped"), "Stopped"],
])("says where the round has got to: %#", (round, words) => {
  expect(stage(round)).toBe(words);
});

it("says what became of the version a round tried", () => {
  expect(verdict(keptRound)).toBe("Version 2 kept");
  expect(verdict({ ...keptRound, kept: null })).toBe(
    "Version 2 is being tried",
  );
  expect(verdict({ ...keptRound, version_tried: null, kept: null })).toBe(
    "No version tried",
  );
});

it("counts a round as open while it runs or waits", () => {
  expect(isOpen({ ...keptRound, status: "running" })).toBe(true);
  expect(isOpen({ ...keptRound, status: "waiting" })).toBe(true);
  expect(isOpen(keptRound)).toBe(false);
  expect(isOpen({ ...keptRound, status: "stopped" })).toBe(false);
});
