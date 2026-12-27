import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { DecisionBadge, StatusBadge } from "./StatusBadge";

afterEach(cleanup);

it("shows a status with its color", () => {
  render(<StatusBadge status="waiting_for_sign_off" />);
  const badge = screen.getByText("Waiting for sign-off");
  expect(badge.className).toBe("badge status-waiting_for_sign_off");
});

it("shows a claim left for a handler", () => {
  render(<StatusBadge status="left_for_handler" />);
  expect(screen.getByText("Left for a handler").className).toBe(
    "badge status-left_for_handler",
  );
});

it("shows a decision with its color", () => {
  render(<DecisionBadge decision="decline" />);
  expect(screen.getByText("Decline").className).toBe("badge decision-decline");
});
