import { expect, it } from "vitest";
import {
  cost,
  dateTime,
  day,
  duration,
  money,
  reading,
  time,
  words,
} from "./format";

it("shows money in US dollars", () => {
  expect(money(1250)).toBe("$1,250.00");
  expect(money(0)).toBe("$0.00");
});

it("shows a calendar date as written in the US", () => {
  expect(day("2026-06-24")).toBe("Jun 24, 2026");
});

it("shows timestamps as a date and time", () => {
  expect(dateTime("2026-11-15T18:00:00+00:00")).toMatch(/^Nov 1[56], 2026, \d/);
  expect(time("2026-11-15T18:00:05+00:00")).toMatch(
    /^\d{1,2}:\d{2}:05\u00a0[AP]M$/,
  );
  // The AM or PM never wraps onto a line of its own.
  expect(dateTime("2026-11-15T18:00:00+00:00")).toMatch(/\d\u00a0[AP]M$/);
});

it("turns keys into words", () => {
  expect(words("emergency_medical")).toBe("Emergency medical");
});

it("splits a reading into its title and text", () => {
  expect(
    reading("Policy wording, section 3: Trip Delay\n\nWe pay.\n\nMore."),
  ).toEqual(["Policy wording, section 3: Trip Delay", "We pay.\n\nMore."]);
  expect(reading("Just a title")).toEqual(["Just a title", ""]);
});

it("shows a model's cost to a hundredth of a cent", () => {
  expect(cost(0.01234)).toBe("$0.0123");
  expect(cost(0.5)).toBe("$0.5000");
  expect(cost(0)).toBe("$0.0000");
});

it("shows seconds, and minutes from a minute up", () => {
  expect(duration(4.4)).toBe("4s");
  expect(duration(59.4)).toBe("59s");
  expect(duration(65)).toBe("1m 05s");
  expect(duration(754.6)).toBe("12m 35s");
});
