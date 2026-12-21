import type { ConfigVersion, RecipeVersion, Settings } from "./api";

export const firstVersion: ConfigVersion = {
  number: 1,
  instructions: "# The UnderCover Agent\n\nYou decide one claim.",
  model: "openai/gpt-6-luna",
  reasoning_effort: "low",
  reason: "The claim agent as it was built.",
  proposed_by: "the claims team",
  approved_by: null,
  created_at: "2026-12-20T09:00:00+00:00",
  round_id: null,
  round_number: null,
  kept: true,
  current: true,
  scores: null,
  before: null,
  diff: [],
};

export const secondVersion: ConfigVersion = {
  ...firstVersion,
  number: 2,
  instructions:
    "# The UnderCover Agent\n\nYou decide one claim.\nRefer a claim with a missing receipt.",
  reasoning_effort: "medium",
  reason: "Most misses approved claims with missing receipts.",
  proposed_by: "the improver",
  approved_by: "Dana Whitfield",
  created_at: "2026-12-20T10:00:00+00:00",
  round_id: "round-1a2b3c4d",
  round_number: 1,
  kept: true,
  current: true,
  scores: {
    evaluation: {
      accuracy: 0.88,
      grade: 2.1,
      cost_per_claim: 0.0012,
      seconds_per_claim: 31,
      runs: 1,
    },
    held_out: {
      accuracy: 0.84,
      grade: 1.95,
      cost_per_claim: 0.0013,
      seconds_per_claim: 33,
      runs: 2,
    },
  },
  before: { number: 1, model: "openai/gpt-6-luna", reasoning_effort: "low" },
  diff: [
    { kind: "gap", lines: 1 },
    { kind: "same", old: 3, new: 3, text: "You decide one claim." },
    {
      kind: "added",
      old: null,
      new: 4,
      text: "Refer a claim with a missing receipt.",
    },
  ],
};

export const rolledBack: ConfigVersion = {
  ...secondVersion,
  number: 3,
  kept: false,
  current: false,
  reason: "Try Gemini.",
  model: "google/gemini-3.5-flash-lite",
  before: { number: 2, model: "openai/gpt-6-luna", reasoning_effort: "medium" },
  diff: [],
  scores: {
    evaluation: null,
    held_out: {
      accuracy: 0.7,
      grade: null,
      cost_per_claim: 0.002,
      seconds_per_claim: 30,
      runs: 2,
    },
  },
};

export const firstRecipe: RecipeVersion = {
  number: 1,
  recipe: "1. Call read_results.\n2. Call propose_change.",
  reason: "The first recipe, from our team's experiment.",
  proposed_by: "the claims team",
  approved_by: null,
  created_at: "2026-12-20T09:00:00+00:00",
  round_id: null,
  current: true,
  diff: [],
};

export const settings: Settings = {
  values: {
    approval_limit: 1000,
    objectives: { accuracy: 0.6, grade: 1 },
    noise: {
      accuracy: 0.1,
      grade: 0.15,
      cost_per_claim: 0.15,
      seconds_per_claim: 0.15,
    },
    tolerance: {
      accuracy: 0.1,
      grade: 0.15,
      cost_per_claim: 1,
      seconds_per_claim: 0.25,
    },
    round_spending_limit: 0.5,
    round_claim_agents: 25,
  },
  changes: {
    approval_limit: null,
    objectives: null,
    noise: null,
    tolerance: null,
    round_spending_limit: {
      changed_by: "Dana Whitfield",
      changed_at: "2026-12-20T11:00:00+00:00",
    },
    round_claim_agents: null,
  },
  models_allowed: [
    {
      model: "openai/gpt-6-luna",
      name: "GPT-6 Luna",
      reasoning_efforts: ["none", "low", "medium"],
      price_per_million_tokens: { input: 0.1, output: 0.5 },
    },
  ],
};
