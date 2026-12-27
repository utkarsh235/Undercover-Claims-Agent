import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { ClaimPage } from "./ClaimPage";
import { claim, stubFetch } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const policy = {
  policy_id: "POL-2001",
  customer_id: "CUS-3001",
  plan: "premium",
  add_ons: ["electronics_plus"],
  purchased_on: "2026-04-22",
  sold_through: "Meridian Air checkout",
  trip: {
    destination: "Rome, Italy",
    departs_on: "2026-06-10",
    returns_on: "2026-06-18",
    trip_cost: 3100,
  },
  travelers: ["Maya Patel"],
  status: "active",
};

const earlier = {
  claim_id: "CLM-0412",
  filed_on: "2024-08-19",
  incident_date: "2024-08-09",
  claim_type: "baggage_delay",
  summary: "Checked bag arrived 30 hours late in Lisbon",
  outcome: "approved",
  amount_paid: 140,
};

function renderClaim() {
  render(
    <MemoryRouter initialEntries={["/claims/CLM-1001"]}>
      <Routes>
        <Route path="/claims/:claimId" element={<ClaimPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

it("shows the claim in full with its policy and history", async () => {
  stubFetch({
    "GET /api/claims/CLM-1001": claim({}),
    "GET /api/claims/CLM-1001/steps": [],
    "GET /api/policies/POL-2001": policy,
    "GET /api/customers/CUS-3001/claims": [earlier],
  });
  renderClaim();
  expect(screen.getByText("Loading the claim...")).toBeDefined();
  expect(
    await screen.findByRole("heading", { name: "Flight home canceled" }),
  ).toBeDefined();
  expect(screen.getByText("Waiting")).toBeDefined();
  expect(
    screen.getByText(/Maya Patel, Trip delay. Incident on Jun 18, 2026/),
  ).toBeDefined();
  expect(
    screen.getByText("My flight home from Rome was canceled."),
  ).toBeDefined();
  expect(screen.getByText("Airport hotel")).toBeDefined();
  expect(screen.getAllByText("$245.00")).toHaveLength(2);
  expect(screen.getByText("Hotel receipt")).toBeDefined();
  expect(screen.getByText("Total paid: $245.")).toBeDefined();

  expect(await screen.findByText("Premium")).toBeDefined();
  expect(screen.getByText("Electronics plus")).toBeDefined();
  expect(
    screen.getByText("Rome, Italy, Jun 10, 2026 to Jun 18, 2026"),
  ).toBeDefined();
  expect(screen.getByText("$3,100.00")).toBeDefined();
  expect(
    screen.getByText("Apr 22, 2026 through Meridian Air checkout"),
  ).toBeDefined();

  const history = await screen.findByRole("region", { name: "Earlier claims" });
  expect(history.textContent).toContain(
    "CLM-0412 Aug 19, 2024: Checked bag arrived 30 hours late in Lisbon. Approved, paid $140.00",
  );
  expect(screen.getByText("No activity yet.")).toBeDefined();
  expect(screen.getByRole("button", { name: "Run the agent" })).toBeDefined();
});

it("shows the agent's steps and a policy without add-ons", async () => {
  stubFetch({
    "GET /api/claims/CLM-1001": claim({ status: "in_progress" }),
    "GET /api/claims/CLM-1001/steps": [
      {
        step_id: 1,
        thread_id: "t-1",
        kind: "notice",
        content: "Read the instructions and the policy wording",
        created_at: "2026-11-14T07:47:13+00:00",
      },
    ],
    "GET /api/policies/POL-2001": { ...policy, add_ons: [] },
    "GET /api/customers/CUS-3001/claims": [],
  });
  renderClaim();
  expect(
    await screen.findByText("Read the instructions and the policy wording"),
  ).toBeDefined();
  expect(await screen.findByText("None")).toBeDefined();
  expect(await screen.findByText("No earlier claims.")).toBeDefined();
});

it("lists the sections the agent read on the current try", async () => {
  const read = (step_id: number, thread_id: string, name: string) => ({
    step_id,
    thread_id,
    kind: "read",
    content: `${name}\n\n## ...`,
    created_at: "2026-11-14T07:47:13+00:00",
  });
  stubFetch({
    "GET /api/claims/CLM-1001": claim({
      status: "in_progress",
      thread_id: "t-2",
    }),
    "GET /api/claims/CLM-1001/steps": [
      read(1, "t-1", "Policy wording, 5. Baggage and Personal Effects"),
      read(2, "t-2", "Policy wording, 3. Trip Delay"),
      read(3, "t-2", "Claims manual, 10. Meals without receipts"),
      read(4, "t-2", "Policy wording, 3. Trip Delay"),
    ],
    "GET /api/policies/POL-2001": policy,
    "GET /api/customers/CUS-3001/claims": [],
  });
  renderClaim();
  const reading = await screen.findByRole("region", {
    name: "What the agent read",
  });
  await vi.waitFor(() => {
    expect(
      [...reading.querySelectorAll("li")].map((li) => li.textContent),
    ).toEqual([
      "Policy wording, 3. Trip Delay",
      "Claims manual, 10. Meals without receipts",
    ]);
  });
});

it("says when the agent has read nothing yet", async () => {
  stubFetch({
    "GET /api/claims/CLM-1001": claim({}),
    "GET /api/claims/CLM-1001/steps": [],
    "GET /api/policies/POL-2001": policy,
    "GET /api/customers/CUS-3001/claims": [],
  });
  renderClaim();
  const reading = await screen.findByRole("region", {
    name: "What the agent read",
  });
  expect(reading.textContent).toContain("Nothing read yet.");
});

it("says when the claim cannot be loaded", async () => {
  stubFetch({});
  renderClaim();
  expect((await screen.findByRole("alert")).textContent).toBe(
    "This claim could not be loaded: No stub for GET /api/claims/CLM-1001",
  );
});
