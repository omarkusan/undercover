import { accessToken } from "./supabase";

export type ClaimStatus =
  | "waiting"
  | "in_progress"
  | "waiting_for_sign_off"
  | "decided"
  | "left_for_handler";
export type Decision = "approve" | "decline" | "refer";

export interface ClaimSummary {
  claim_id: string;
  customer_name: string;
  claim_type: string;
  summary: string;
  submitted_on: string;
  amount_claimed: number;
  status: ClaimStatus;
  decision: Decision | null;
  payout: number | null;
  paid_amount: number | null;
}

export interface ClaimItem {
  description: string;
  category: string;
  amount: number;
}

export interface ClaimDocument {
  name: string;
  type: string;
  content: string;
}

export interface Claim extends ClaimSummary {
  policy_id: string;
  customer_id: string;
  incident_date: string;
  incident_location: string;
  story: string;
  items: ClaimItem[];
  documents: ClaimDocument[];
  attempts: number;
  thread_id: string | null;
  reasons: string | null;
  policy_section: string | null;
  decided_at: string | null;
  signed_off_by: string | null;
  signed_off_at: string | null;
  paid_at: string | null;
  evaluation_id: string | null;
}

export interface Policy {
  policy_id: string;
  plan: string;
  add_ons: string[];
  purchased_on: string;
  trip: {
    destination: string;
    departs_on: string;
    returns_on: string;
    trip_cost: number;
  };
  travelers: string[];
}

export interface PreviousClaim {
  claim_id: string;
  filed_on: string;
  claim_type: string;
  summary: string;
  outcome: string;
  amount_paid: number;
}

export interface Handler {
  handler_id: string;
  name: string;
  role: string;
  can_approve_over_limit: boolean;
}

export interface SignedInHandler extends Handler {
  email: string;
}

export interface Step {
  step_id: number;
  thread_id: string;
  kind: "tool_call" | "tool_result" | "reading" | "message" | "problem";
  text: string;
  created_at: string;
}

export type RunStatus = "running" | "finished" | "stopped";

export interface RunClaim {
  claim_id: string;
  customer_name: string;
  status: ClaimStatus;
  decision: Decision | null;
  payout: number | null;
  paid_amount: number | null;
  started_at: string | null;
  seconds: number;
  cost: number;
}

export interface RunSummary {
  approved: number;
  declined: number;
  referred: number;
  waiting_for_sign_off: { claim_id: string; payout: number }[];
  left_for_handler: string[];
  in_progress: string[];
}

export interface Dispatch {
  run_id: string;
  number: number;
  kind: "dispatch";
  status: RunStatus;
  max_concurrency: number;
  model: string;
  reasoning_effort: string;
  config_version: number;
  started_at: string;
  finished_at: string | null;
  claims: RunClaim[];
  seconds: number;
  agent_seconds: number;
  cost: number;
  summary: RunSummary | null;
}

export interface Started {
  run_id: string;
}

export type ClaimSet = "evaluation" | "held_out";

export interface Measures {
  decision_accuracy: number;
  accuracy: number;
  mistake_cost: number;
  straight_through: number;
  cost_per_claim: number;
  seconds_per_claim: number;
  /** The judge's average grade, from 0 for F to 3 for A, or null if none graded. */
  grade: number | null;
  judge_cost: number;
}

interface EvaluationRun {
  run_id: string;
  round_id: string | null;
  number: number;
  kind: "evaluation";
  status: RunStatus;
  claim_set: ClaimSet;
  tiny: boolean;
  max_concurrency: number;
  model: string;
  reasoning_effort: string;
  config_version: number;
  started_at: string;
  finished_at: string | null;
  seconds: number;
  measures: Measures | null;
}

export interface EvaluationSummary extends EvaluationRun {
  claim_count: number;
}

export type Letter = "F" | "C" | "B" | "A";

export interface ScoredClaim extends RunClaim {
  reasons: string | null;
  policy_section: string | null;
  /** The judge's grade, or null when it couldn't grade the copy. */
  grade: number | null;
  letter: Letter | null;
  /** How likely the judge thinks it is that the agent gave the handler's
   * grounds, and the handler's section. */
  same_grounds: number | null;
  same_section: number | null;
  judge_cost: number | null;
  copied_from: string;
  handler_decision: Decision;
  handler_payout: number;
  decision_right: boolean;
  right: boolean;
  mistake_cost: number;
  referred: boolean;
}

export interface Evaluation extends EvaluationRun {
  claims: ScoredClaim[];
}

export interface Objectives {
  accuracy: number;
  grade: number;
}

export interface Margins {
  accuracy: number;
  grade: number;
  cost_per_claim: number;
  seconds_per_claim: number;
}

export interface SettingValues {
  approval_limit: number;
  objectives: Objectives;
  noise: Margins;
  tolerance: Margins;
  round_spending_limit: number;
  round_claim_agents: number;
}

export type SettingName = keyof SettingValues;

export interface AllowedModel {
  model: string;
  name: string;
  reasoning_efforts: string[];
  price_per_million_tokens: { input: number; output: number };
}

export interface Settings {
  values: SettingValues;
  changes: Record<
    SettingName,
    { changed_by: string; changed_at: string } | null
  >;
  models_allowed: AllowedModel[];
}

export interface DiffLine {
  kind: "same" | "added" | "removed" | "gap";
  old?: number | null;
  new?: number | null;
  text?: string;
  lines?: number;
}

export interface VersionScores {
  accuracy: number;
  grade: number | null;
  cost_per_claim: number;
  seconds_per_claim: number;
  runs: number;
}

export interface ConfigVersion {
  number: number;
  instructions: string;
  model: string;
  reasoning_effort: string;
  reason: string;
  proposed_by: string;
  approved_by: string | null;
  created_at: string;
  round_id: string | null;
  /** The number of the round the version came from, such as 2 for Round 2. */
  round_number: number | null;
  kept: boolean | null;
  current: boolean;
  scores: {
    evaluation: VersionScores | null;
    held_out: VersionScores | null;
  } | null;
  before: { number: number; model: string; reasoning_effort: string } | null;
  diff: DiffLine[];
}

export interface AgentVersion {
  number: number;
  model: string;
  reasoning_effort: string;
  instructions: string;
}

export interface RecipeVersion {
  number: number;
  recipe: string;
  reason: string;
  proposed_by: string;
  approved_by: string | null;
  created_at: string;
  round_id: string | null;
  current: boolean;
  diff: DiffLine[];
}

export type RoundStatus = "running" | "waiting" | "finished" | "stopped";

export type RoundStage =
  | "first_evaluations"
  | "improver"
  | "change_waiting"
  | "evaluations"
  | "verdict"
  | "recipe_waiting"
  | "finished"
  | "stopped";

export interface ChangeProposal {
  kind: "change";
  instructions: string;
  model: string;
  reasoning_effort: string;
  reason: string;
  before: { number: number; model: string; reasoning_effort: string };
  /** Whether the model and effort are among the models allowed. */
  allowed: boolean;
  diff: DiffLine[];
}

export interface RecipeProposal {
  kind: "recipe";
  recipe: string;
  reason: string;
  before: { number: number };
  diff: DiffLine[];
}

export interface RoundDecision {
  decision_id: number;
  kind: "change" | "recipe";
  decision: "approve" | "reject";
  reason: string;
  handler_id: string;
  handler: string | null;
  decided_at: string;
}

export interface Round {
  number: number;
  round_id: string;
  status: RoundStatus;
  stage: RoundStage;
  /** Which of the three evaluations is running, 1, 2 or 3, in a stage of them. */
  progress: number | null;
  recipe_version: number;
  settings: SettingValues;
  started_by: string;
  started_at: string;
  finished_at: string | null;
  current_version: number;
  version_tried: number | null;
  /** The version tried, with the improver's reason for it. */
  tried: { model: string; reasoning_effort: string; reason: string } | null;
  held_out_before: VersionScores | null;
  held_out_after: VersionScores | null;
  kept: boolean | null;
  why: string | null;
  proposal: ChangeProposal | RecipeProposal | null;
  decisions: RoundDecision[];
  spent: number;
  spending_limit: number;
}

export interface RoundDetail extends Round {
  evaluations: EvaluationSummary[];
}

/** An answer from the backend that isn't a success, with its status. */
export class Refusal extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** Ask the backend, sending the signed-in handler's token with every request. */
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await accessToken();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path, { ...init, headers });
  if (!response.ok) {
    const { detail } = (await response.json()) as { detail: unknown };
    throw new Refusal(
      typeof detail === "string"
        ? detail
        : `${path} answered ${String(response.status)}`,
      response.status,
    );
  }
  return (await response.json()) as T;
}

function send<T>(method: "POST" | "PUT", path: string, body: object) {
  return request<T>(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function post<T>(path: string, body: object): Promise<T> {
  return send<T>("POST", path, body);
}

export const api = {
  claims: () => request<ClaimSummary[]>("/api/claims"),
  claim: (claimId: string) => request<Claim>(`/api/claims/${claimId}`),
  steps: (claimId: string) => request<Step[]>(`/api/claims/${claimId}/steps`),
  policy: (policyId: string) => request<Policy>(`/api/policies/${policyId}`),
  history: (customerId: string) =>
    request<PreviousClaim[]>(`/api/customers/${customerId}/claims`),
  me: () => request<SignedInHandler>("/api/me"),
  handlers: () => request<Handler[]>("/api/handlers"),
  settings: () => request<Settings>("/api/settings"),
  changeSettings: (values: SettingValues) =>
    send<Settings>("PUT", "/api/settings", values),
  versions: () => request<ConfigVersion[]>("/api/configuration/versions"),
  agentVersion: (number: number) =>
    request<AgentVersion>(
      `/api/configuration/versions/${String(number)}/agent`,
    ),
  recipes: () => request<RecipeVersion[]>("/api/recipes"),
  rounds: () => request<Round[]>("/api/rounds"),
  round: (roundId: string) => request<RoundDetail>(`/api/rounds/${roundId}`),
  startRound: () => post<{ round_id: string }>("/api/rounds/start", {}),
  stopRound: (roundId: string) =>
    post<Round>(`/api/rounds/${roundId}/stop`, {}),
  approveProposal: (roundId: string) =>
    post<{ round_id: string }>(`/api/rounds/${roundId}/approve`, {}),
  rejectProposal: (roundId: string, reason: string) =>
    post<{ round_id: string }>(`/api/rounds/${roundId}/reject`, { reason }),
  latestDispatch: () => request<Dispatch | null>("/api/dispatches/latest"),
  startDispatch: (claimAgents: number) =>
    post<Started>("/api/dispatches/start", { max_concurrency: claimAgents }),
  evaluations: () => request<EvaluationSummary[]>("/api/evaluations"),
  evaluation: (runId: string) =>
    request<Evaluation>(`/api/evaluations/${runId}`),
  startEvaluation: (claimAgents: number, claimSet: ClaimSet, tiny: boolean) =>
    post<Started>("/api/evaluations/start", {
      max_concurrency: claimAgents,
      claim_set: claimSet,
      tiny,
    }),
  signOff: (claimId: string) =>
    request<Claim>(`/api/claims/${claimId}/sign-off`, { method: "POST" }),
};
