import { expect, it } from "vitest";
import {
  formatDate,
  formatLabel,
  formatMoney,
  formatTime,
  RUN_LABELS,
  STATUS_LABELS,
  TODO_LABELS,
} from "./format";

it("formats money in US dollars", () => {
  expect(formatMoney(1250)).toBe("$1,250.00");
  expect(formatMoney(0)).toBe("$0.00");
});

it("formats a date", () => {
  expect(formatDate("2026-06-24")).toBe("Jun 24, 2026");
});

it("formats a time", () => {
  expect(formatTime("2026-11-14T07:47:13+00:00")).toMatch(
    /^\d{1,2}:\d{2}:13\s(AM|PM)$/,
  );
});

it("turns a code into a label", () => {
  expect(formatLabel("trip_delay")).toBe("Trip delay");
  expect(formatLabel("baggage")).toBe("Baggage");
});

it("labels the run's states in plain words", () => {
  expect(STATUS_LABELS.left_for_handler).toBe("Left for a handler");
  expect(Object.values(TODO_LABELS)).toEqual([
    "To do",
    "In progress",
    "Done",
    "Left for a handler",
  ]);
  expect(Object.values(RUN_LABELS)).toEqual(["Running", "Finished", "Failed"]);
});
