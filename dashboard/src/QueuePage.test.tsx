import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { QueuePage } from "./QueuePage";
import { claimSummary, stubFetch } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderQueue() {
  render(
    <MemoryRouter>
      <QueuePage />
    </MemoryRouter>,
  );
}

it("lists the claims with their status and decision", async () => {
  stubFetch({
    "GET /api/claims": [
      claimSummary({
        status: "decided",
        decision: "approve",
        payout: 420,
      }),
      claimSummary({
        claim_id: "CLM-1002",
        customer_name: "Omar Haddad",
        claim_type: "baggage",
        amount_claimed: 1150,
      }),
      claimSummary({
        claim_id: "CLM-1003",
        status: "decided",
        decision: "decline",
        payout: 0,
      }),
    ],
  });
  renderQueue();
  expect(screen.getByText("Loading the queue...")).toBeDefined();
  const row = (await screen.findByRole("link", { name: "CLM-1002" })).closest(
    "tr",
  );
  if (!row) throw new Error("no row for CLM-1002");
  expect(row.textContent).toContain("Omar Haddad");
  expect(row.textContent).toContain("Baggage");
  expect(row.textContent).toContain("$1,150.00");
  expect(row.textContent).toContain("Jun 24, 2026");
  expect(row.textContent).toContain("Waiting");
  expect(
    screen.getByRole("link", { name: "CLM-1002" }).getAttribute("href"),
  ).toBe("/claims/CLM-1002");

  const approved = screen.getByRole("link", { name: "CLM-1001" }).closest("tr");
  expect(approved?.textContent).toContain("Approve $420.00");
  const declined = screen.getByRole("link", { name: "CLM-1003" }).closest("tr");
  expect(declined?.textContent).toContain("Decline");
  expect(declined?.textContent).not.toContain("$0.00");
});

it("counts the claims in each status", async () => {
  stubFetch({
    "GET /api/claims": [
      claimSummary({}),
      claimSummary({ claim_id: "CLM-1002" }),
      claimSummary({ claim_id: "CLM-1003", status: "in_progress" }),
      claimSummary({ claim_id: "CLM-1004", status: "left_for_handler" }),
    ],
  });
  renderQueue();
  const counts = await screen.findByRole("list", { name: "Claims by status" });
  const tiles = within(counts).getAllByRole("listitem");
  expect(tiles.map((tile) => tile.textContent)).toEqual([
    "2Waiting",
    "1In progress",
    "0Waiting for sign-off",
    "0Decided",
    "1Left for a handler",
  ]);
});

it("offers to run the queue, capped at the claims waiting", async () => {
  stubFetch({
    "GET /api/claims": [
      claimSummary({}),
      claimSummary({ claim_id: "CLM-1002" }),
      claimSummary({ claim_id: "CLM-1003", status: "decided" }),
    ],
    "GET /api/runs": [],
  });
  renderQueue();
  const panel = await screen.findByRole("region", { name: "Run the queue" });
  expect(within(panel).getByText("No runs yet.")).toBeDefined();
  expect(
    within(panel).getByLabelText<HTMLInputElement>("Claims to work").value,
  ).toBe("2");
});

it("says when the queue cannot be loaded", async () => {
  stubFetch({});
  renderQueue();
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The queue could not be loaded: No stub for GET /api/claims",
  );
});
