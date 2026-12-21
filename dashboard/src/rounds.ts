import type { Round, RoundStage, RoundStatus } from "./api";
import type { Tone } from "./StatusChip";

/** A round is open while it runs or waits for a handler. */
export function isOpen(round: Round): boolean {
  return round.status === "running" || round.status === "waiting";
}

export const roundStatuses: Record<RoundStatus, [Tone, string]> = {
  running: ["blue", "Running"],
  waiting: ["yellow", "Waiting for approval"],
  finished: ["green", "Finished"],
  stopped: ["orange", "Stopped"],
};

/** What became of the version a round tried. */
export function verdict(round: Round): string {
  if (round.version_tried === null) return "No version tried";
  const version = `Version ${String(round.version_tried)}`;
  if (round.kept === null) return `${version} is being tried`;
  return round.kept ? `${version} kept` : `${version} rolled back`;
}

function ofThree(label: string, round: Round): string {
  return round.progress ? `${label}, ${String(round.progress)} of 3` : label;
}

const stages: Record<RoundStage, (round: Round) => string> = {
  first_evaluations: (round) => ofThree("First evaluations", round),
  improver: () => "Improver working",
  change_waiting: () => "Change waiting for approval",
  evaluations: (round) => ofThree("Evaluations", round),
  verdict: (round) => `Verdict: ${verdict(round).toLowerCase()}`,
  recipe_waiting: () => "Recipe waiting for approval",
  finished: () => "Finished",
  stopped: () => "Stopped",
};

/** Where a round has got to, such as "Evaluations, 2 of 3". */
export function stage(round: Round): string {
  return stages[round.stage](round);
}
