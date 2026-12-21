import type { Evaluation, EvaluationSummary, ScoredClaim } from "./api";

export const finishedSummary: EvaluationSummary = {
  run_id: "evaluation-1a2b3c4d",
  round_id: null,
  number: 4,
  kind: "evaluation",
  status: "finished",
  claim_set: "evaluation",
  tiny: true,
  max_concurrency: 5,
  model: "openai/gpt-6-luna",
  reasoning_effort: "low",
  config_version: 1,
  started_at: "2026-12-18T09:00:00+00:00",
  finished_at: "2026-12-18T09:02:30+00:00",
  seconds: 150,
  measures: {
    decision_accuracy: 0.6,
    accuracy: 0.4,
    mistake_cost: 2760,
    straight_through: 0.8,
    cost_per_claim: 0.02,
    seconds_per_claim: 20,
    grade: 1.6,
    judge_cost: 0.00008,
  },
  claim_count: 5,
};

export const runningSummary: EvaluationSummary = {
  ...finishedSummary,
  run_id: "evaluation-5e6f7a8b",
  number: 5,
  status: "running",
  claim_set: "held_out",
  tiny: false,
  finished_at: null,
  seconds: 42,
  measures: null,
  claim_count: 25,
};

const scored: Omit<ScoredClaim, "claim_id" | "copied_from"> = {
  customer_name: "Greg Kowalski",
  status: "decided",
  decision: "approve",
  payout: 50,
  paid_amount: 50,
  reasons: "The bag was lost.",
  policy_section: "Section 5",
  grade: 2.3,
  letter: "B",
  same_grounds: 0.92,
  same_section: 0.81,
  judge_cost: 0.00002,
  started_at: "2026-12-18T09:00:00+00:00",
  seconds: 10,
  cost: 0.01,
  handler_decision: "approve",
  handler_payout: 50,
  decision_right: true,
  right: true,
  mistake_cost: 0,
  referred: false,
};

export const rightClaim: ScoredClaim = {
  ...scored,
  claim_id: "CLM-1007-E4",
  copied_from: "CLM-1007",
};

export const missedClaim: ScoredClaim = {
  ...scored,
  claim_id: "CLM-1021-E4",
  copied_from: "CLM-1021",
  customer_name: "Camille Fontaine",
  decision: "decline",
  payout: 0,
  paid_amount: null,
  handler_payout: 825,
  decision_right: false,
  right: false,
  mistake_cost: 1500,
  // The judge couldn't grade this one.
  grade: null,
  letter: null,
  same_grounds: null,
  same_section: null,
  judge_cost: null,
};

export const undecidedClaim: ScoredClaim = {
  ...scored,
  claim_id: "CLM-1017-E4",
  copied_from: "CLM-1017",
  customer_name: "Emily Nguyen",
  status: "left_for_handler",
  decision: null,
  payout: null,
  paid_amount: null,
  handler_decision: "refer",
  handler_payout: 0,
  referred: true,
  // Undecided, so an F without asking the judge.
  reasons: null,
  policy_section: null,
  grade: 0,
  letter: "F",
  same_grounds: 0,
  same_section: 0,
  judge_cost: 0,
};

export const evaluation: Evaluation = {
  ...finishedSummary,
  claims: [rightClaim, undecidedClaim, missedClaim],
};
