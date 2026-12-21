import type { Round, RoundDetail } from "./api";
import { settings } from "./configuration.testing";
import { finishedSummary } from "./scoreboard.testing";

const heldOutBefore = {
  accuracy: 0.72,
  grade: 1.6,
  cost_per_claim: 0.0012,
  seconds_per_claim: 31,
  runs: 2,
};

/** Round 1, finished: it tried version 2 and kept it. */
export const keptRound: Round = {
  number: 1,
  round_id: "round-1a2b3c4d",
  status: "finished",
  stage: "verdict",
  progress: null,
  recipe_version: 1,
  settings: settings.values,
  started_by: "Dana Whitfield",
  started_at: "2026-12-20T10:00:00+00:00",
  finished_at: "2026-12-20T10:40:00+00:00",
  current_version: 1,
  version_tried: 2,
  tried: {
    model: "openai/gpt-6-luna",
    reasoning_effort: "medium",
    reason: "Most misses approved claims with missing receipts.",
  },
  held_out_before: heldOutBefore,
  held_out_after: {
    accuracy: 0.84,
    grade: 1.95,
    cost_per_claim: 0.0013,
    seconds_per_claim: 33,
    runs: 2,
  },
  kept: true,
  why: "accuracy and the grade improved by more than the noise",
  proposal: null,
  decisions: [
    {
      decision_id: 1,
      kind: "change",
      decision: "reject",
      reason: "Say which section covers receipts.",
      handler_id: "HND-01",
      handler: "Dana Whitfield",
      decided_at: "2026-12-20T10:10:00+00:00",
    },
    {
      decision_id: 2,
      kind: "change",
      decision: "approve",
      reason: "",
      handler_id: "HND-01",
      handler: "Dana Whitfield",
      decided_at: "2026-12-20T10:15:00+00:00",
    },
  ],
  spent: 0.31,
  spending_limit: 0.5,
};

/** Round 2, stopped before it tried anything. */
export const stoppedRound: Round = {
  ...keptRound,
  number: 2,
  round_id: "round-5e6f7a8b",
  status: "stopped",
  stage: "stopped",
  recipe_version: 2,
  started_by: "Dana Whitfield",
  current_version: 2,
  version_tried: null,
  tried: null,
  held_out_before: null,
  held_out_after: null,
  kept: null,
  why: "the round was stopped before its verdict",
  decisions: [],
  spent: 0.02,
};

/** Round 3, open, with a change waiting for approval. */
export const waitingRound: Round = {
  ...keptRound,
  number: 3,
  round_id: "round-9c0d1e2f",
  status: "waiting",
  stage: "change_waiting",
  finished_at: null,
  current_version: 2,
  version_tried: null,
  tried: null,
  held_out_before: null,
  held_out_after: null,
  kept: null,
  why: null,
  decisions: [],
  spent: 0.12,
  proposal: {
    kind: "change",
    instructions:
      "You decide one claim.\nRefer a claim with a missing receipt.",
    model: "openai/gpt-6-luna",
    reasoning_effort: "medium",
    reason: "Missing receipts were the commonest mistake.",
    before: { number: 2, model: "openai/gpt-6-luna", reasoning_effort: "low" },
    allowed: true,
    diff: [
      { kind: "same", old: 1, new: 1, text: "You decide one claim." },
      {
        kind: "added",
        old: null,
        new: 2,
        text: "Refer a claim with a missing receipt.",
      },
    ],
  },
};

/** Round 3 at its last step, with a better recipe waiting. */
export const recipeRound: Round = {
  ...waitingRound,
  stage: "recipe_waiting",
  version_tried: 3,
  kept: false,
  proposal: {
    kind: "recipe",
    recipe: "1. Read the results.\n2. Propose one change.",
    reason: "A shorter recipe wastes fewer calls.",
    before: { number: 1 },
    diff: [
      { kind: "removed", old: 1, new: null, text: "1. Call read_results." },
      { kind: "added", old: null, new: 1, text: "1. Read the results." },
    ],
  },
};

/** Round 3 running its evaluations of version 3. */
export const evaluatingRound: Round = {
  ...waitingRound,
  status: "running",
  stage: "evaluations",
  progress: 2,
  version_tried: 3,
  proposal: null,
};

export const keptDetail: RoundDetail = {
  ...keptRound,
  evaluations: [
    {
      ...finishedSummary,
      run_id: "evaluation-v2-held-out",
      round_id: keptRound.round_id,
      claim_set: "held_out",
      tiny: false,
      config_version: 2,
      claim_count: 25,
    },
    {
      ...finishedSummary,
      run_id: "evaluation-v2-running",
      round_id: keptRound.round_id,
      status: "running",
      claim_set: "held_out",
      tiny: false,
      config_version: 2,
      measures: null,
      claim_count: 25,
    },
  ],
};
