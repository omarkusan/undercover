// The settings a handler can change, each with how it's shown and entered.
import type { Margins, SettingName, SettingValues } from "./api";
import { money, percent } from "./format";
import { MAX_CLAIM_AGENTS } from "./runs";

export type Unit =
  "dollars" | "share" | "points" | "grade" | "fraction" | "count";

export interface Field {
  id: string;
  label: string;
  setting: SettingName;
  unit: Unit;
  get: (values: SettingValues) => number;
  set: (values: SettingValues, value: number) => SettingValues;
}

export const MEASURES: [keyof Margins, string, Unit][] = [
  ["accuracy", "Held-out accuracy", "points"],
  ["grade", "Judge's grade", "grade"],
  ["cost_per_claim", "Cost per claim", "fraction"],
  ["seconds_per_claim", "Time per claim", "fraction"],
];

function margin(setting: "noise" | "tolerance", measure: keyof Margins) {
  const [, label, unit] = MEASURES.find(([key]) => key === measure) ?? [];
  return {
    id: `${setting}-${measure}`,
    label: `${setting === "noise" ? "Noise" : "Tolerance"} on ${(label ?? "").toLowerCase()}`,
    setting,
    unit: unit ?? "fraction",
    get: (values: SettingValues) => values[setting][measure],
    set: (values: SettingValues, value: number) => ({
      ...values,
      [setting]: { ...values[setting], [measure]: value },
    }),
  };
}

export const FIELDS: Field[] = [
  {
    id: "approval-limit",
    label: "Approval limit",
    setting: "approval_limit",
    unit: "dollars",
    get: (values) => values.approval_limit,
    set: (values, value) => ({ ...values, approval_limit: value }),
  },
  {
    id: "objective-accuracy",
    label: "Floor on held-out accuracy",
    setting: "objectives",
    unit: "share",
    get: (values) => values.objectives.accuracy,
    set: (values, value) => ({
      ...values,
      objectives: { ...values.objectives, accuracy: value },
    }),
  },
  {
    id: "objective-grade",
    label: "Floor on the judge's grade",
    setting: "objectives",
    unit: "grade",
    get: (values) => values.objectives.grade,
    set: (values, value) => ({
      ...values,
      objectives: { ...values.objectives, grade: value },
    }),
  },
  ...MEASURES.flatMap(([measure]) => [
    margin("noise", measure),
    margin("tolerance", measure),
  ]),
  {
    id: "spending-limit",
    label: "Spending limit for each round",
    setting: "round_spending_limit",
    unit: "dollars",
    get: (values) => values.round_spending_limit,
    set: (values, value) => ({ ...values, round_spending_limit: value }),
  },
  {
    id: "round-claim-agents",
    label: "Claim agents at once in the improver's evaluations",
    setting: "round_claim_agents",
    unit: "count",
    get: (values) => values.round_claim_agents,
    set: (values, value) => ({ ...values, round_claim_agents: value }),
  },
];

export const field = (id: string) =>
  FIELDS.find((found) => found.id === id) ?? FIELDS[0];

export function shown(unit: Unit, value: number): string {
  if (Number.isNaN(value)) return "Not a number";
  if (unit === "dollars") return money(value);
  if (unit === "share") return percent(value);
  if (unit === "points")
    return `${String(Math.round(value * 100))} percentage points`;
  if (unit === "fraction") return percent(value);
  if (unit === "grade") return value.toFixed(2);
  return String(value);
}

/** The number in the field: shares and fractions are entered as percentages. */
export function entered(unit: Unit, value: number): number {
  return ["share", "points", "fraction"].includes(unit)
    ? Math.round(value * 10000) / 100
    : value;
}

export function stored(unit: Unit, value: number): number {
  return ["share", "points", "fraction"].includes(unit) ? value / 100 : value;
}

export function valid(values: SettingValues): boolean {
  return (
    FIELDS.every((found) => Number.isFinite(found.get(values))) &&
    values.approval_limit > 0 &&
    values.round_spending_limit > 0 &&
    Number.isInteger(values.round_claim_agents) &&
    values.round_claim_agents >= 1 &&
    values.round_claim_agents <= MAX_CLAIM_AGENTS
  );
}

export function changesBetween(before: SettingValues, after: SettingValues) {
  return FIELDS.filter((found) => found.get(before) !== found.get(after)).map(
    (found) =>
      `${found.label}: ${shown(found.unit, found.get(before))} to ${shown(found.unit, found.get(after))}`,
  );
}
