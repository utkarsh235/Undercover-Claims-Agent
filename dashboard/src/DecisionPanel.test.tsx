import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DecisionPanel } from "./DecisionPanel";
import { claim, stubFetch } from "./testing";
import type { Decision } from "./types";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function decision(overrides: Partial<Decision>): Decision {
  return {
    decision: "approve",
    payout: 420,
    reason: "The delay is covered.",
    policy_section: "Section 3, Trip Delay",
    decided_at: "2026-11-14T07:47:13+00:00",
    ...overrides,
  };
}

it("offers to run the agent on a waiting claim", async () => {
  const fetchMock = stubFetch({
    "POST /api/claims/CLM-1001/runs": { thread_id: "t-1" },
  });
  const onChange = vi.fn();
  render(<DecisionPanel claim={claim({})} onChange={onChange} />);
  expect(
    screen.getByText("The agent has not decided this claim yet."),
  ).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Run the agent" }));
  expect(
    screen.getByRole("button", { name: "Starting the agent..." }),
  ).toHaveProperty("disabled", true);
  await vi.waitFor(() => {
    expect(onChange).toHaveBeenCalled();
  });
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/claims/CLM-1001/runs",
    expect.objectContaining({ method: "POST" }),
  );
});

it("says when the agent could not start", async () => {
  stubFetch({});
  render(<DecisionPanel claim={claim({})} onChange={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Run the agent" }));
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The agent could not start: No stub for POST /api/claims/CLM-1001/runs",
  );
  expect(screen.getByRole("button", { name: "Run the agent" })).toHaveProperty(
    "disabled",
    false,
  );
});

it("shows the agent at work on a claim in progress", () => {
  render(
    <DecisionPanel
      claim={claim({ status: "in_progress" })}
      onChange={vi.fn()}
    />,
  );
  expect(screen.getByText(/The agent is working on this claim/)).toBeDefined();
  expect(screen.queryByRole("button")).toBeNull();
});

it("shows an approval that has been paid", () => {
  render(
    <DecisionPanel
      claim={claim({
        status: "decided",
        decision: decision({}),
        payment: { amount: 420, paid_at: "2026-11-14T07:47:15+00:00" },
      })}
      onChange={vi.fn()}
    />,
  );
  expect(screen.getByText("Approve")).toBeDefined();
  expect(screen.getByText("$420.00", { selector: ".payout" })).toBeDefined();
  expect(screen.getByText("The delay is covered.")).toBeDefined();
  expect(screen.getByText("Policy: Section 3, Trip Delay")).toBeDefined();
  expect(screen.getByText(/^Paid/).textContent).toBe(
    "Paid $420.00 on Nov 14, 2026",
  );
  expect(screen.queryByRole("button")).toBeNull();
});

it("shows an approval not yet paid", () => {
  render(
    <DecisionPanel
      claim={claim({ status: "decided", decision: decision({}) })}
      onChange={vi.fn()}
    />,
  );
  expect(screen.getByText("Not paid yet")).toBeDefined();
});

it("shows an approval waiting for sign-off", async () => {
  stubFetch({ "GET /api/handlers": [] });
  render(
    <DecisionPanel
      claim={claim({
        status: "waiting_for_sign_off",
        decision: decision({ payout: 3750 }),
      })}
      onChange={vi.fn()}
    />,
  );
  expect(screen.getByText("$3,750.00")).toBeDefined();
  expect(
    screen.getByText("The payment waits for a handler's sign-off."),
  ).toBeDefined();
  expect(
    await screen.findByRole("button", { name: "Sign off and pay $3,750.00" }),
  ).toBeDefined();
});

it("shows who signed off", () => {
  render(
    <DecisionPanel
      claim={claim({
        status: "decided",
        decision: decision({ payout: 3750 }),
        sign_off: {
          handler_id: "HND-01",
          handler_name: "Dana Whitfield",
          signed_off_at: "2026-11-14T08:00:00+00:00",
        },
        payment: { amount: 3750, paid_at: "2026-11-14T08:00:00+00:00" },
      })}
      onChange={vi.fn()}
    />,
  );
  expect(screen.getByText("Signed off by Dana Whitfield")).toBeDefined();
});

it.each(["decline", "refer"] as const)(
  "shows a %s without a payout or payment",
  (kind) => {
    render(
      <DecisionPanel
        claim={claim({
          status: "decided",
          decision: decision({ decision: kind, payout: 0 }),
        })}
        onChange={vi.fn()}
      />,
    );
    expect(
      screen.getByText(kind === "decline" ? "Decline" : "Refer"),
    ).toBeDefined();
    expect(screen.queryByText("$0.00")).toBeNull();
    expect(screen.queryByText("Not paid yet")).toBeNull();
  },
);
