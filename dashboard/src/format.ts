import type { ClaimSet, ClaimStatus, Decision } from "./api";

export const STATES: ClaimStatus[] = [
  "waiting",
  "in_progress",
  "waiting_for_sign_off",
  "decided",
  "left_for_handler",
];

export const statusLabels: Record<ClaimStatus, string> = {
  waiting: "Waiting",
  in_progress: "In progress",
  waiting_for_sign_off: "Waiting for sign-off",
  decided: "Decided",
  left_for_handler: "Left for a handler",
};

export const decisionLabels: Record<Decision, string> = {
  approve: "Approve",
  decline: "Decline",
  refer: "Refer",
};

export const claimSetLabels: Record<ClaimSet, string> = {
  evaluation: "The evaluation set",
  held_out: "The held-out set",
};

/** Which claims an evaluation worked: its set, and whether only the tiny five. */
export function setName(evaluation: {
  claim_set: ClaimSet;
  tiny: boolean;
}): string {
  const name = claimSetLabels[evaluation.claim_set];
  return evaluation.tiny ? `${name}, tiny claims` : name;
}

const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

const modelCost = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 4,
  maximumFractionDigits: 4,
});

const calendarDay = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeZone: "UTC",
});

const moment = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeStyle: "short",
});

const clock = new Intl.DateTimeFormat("en-US", { timeStyle: "medium" });

export function money(amount: number): string {
  return dollars.format(amount);
}

/** A model's cost, always to a hundredth of a cent so costs line up, such as
 * $0.0120. */
export function cost(amount: number): string {
  return modelCost.format(amount);
}

/** A number of seconds, shown as 42s, or as 3m 05s from a minute up. */
export function duration(seconds: number): string {
  const whole = Math.round(seconds);
  if (whole < 60) return `${String(whole)}s`;
  const minutes = Math.floor(whole / 60);
  return `${String(minutes)}m ${String(whole % 60).padStart(2, "0")}s`;
}

/** A share such as 0.6, shown as 60%. */
export function percent(share: number): string {
  return `${String(Math.round(share * 100))}%`;
}

/** A calendar date such as 2026-06-24, shown as Jun 24, 2026. */
export function day(isoDate: string): string {
  return calendarDay.format(new Date(isoDate));
}

/** A time's AM or PM, kept on the same line as the time. */
function keepTogether(text: string): string {
  return text.replace(/\s(AM|PM)$/, "\u00a0$1");
}

/** A timestamp shown as a local date and time. */
export function dateTime(timestamp: string): string {
  return keepTogether(moment.format(new Date(timestamp)));
}

/** A timestamp shown as a local time of day. */
export function time(timestamp: string): string {
  return keepTogether(clock.format(new Date(timestamp)));
}

/** A key such as trip_delay, shown as Trip delay. */
export function words(key: string): string {
  const text = key.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** A reading's text, split into its title and the section's text. */
export function reading(text: string): [string, string] {
  const at = text.indexOf("\n\n");
  return at === -1 ? [text, ""] : [text.slice(0, at), text.slice(at + 2)];
}

/** The judge's grade, from 0 for F to 3 for A, such as 2.15. */
export function gradeScore(grade: number): string {
  return grade.toFixed(2);
}

/** One of the judge's checks, yes when it thinks it more likely than not. */
export function check(probability: number): string {
  return probability > 0.5 ? "Yes" : "No";
}
