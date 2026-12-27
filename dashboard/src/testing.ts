import { vi } from "vitest";
import type { Claim, ClaimSummary } from "./types";

// Stub fetch with replies keyed by "METHOD /api/path". Anything else is a 404.
export function stubFetch(routes: Record<string, unknown>) {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url}`;
    const reply =
      key in routes
        ? Response.json(routes[key])
        : Response.json({ detail: `No stub for ${key}` }, { status: 404 });
    return Promise.resolve(reply);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export function claimSummary(overrides: Partial<ClaimSummary>): ClaimSummary {
  return {
    claim_id: "CLM-1001",
    customer_name: "Maya Patel",
    claim_type: "trip_delay",
    summary: "Flight home canceled",
    amount_claimed: 420,
    submitted_on: "2026-06-24",
    status: "waiting",
    attempts: 0,
    decision: null,
    payout: null,
    ...overrides,
  };
}

export function claim(overrides: Partial<Claim>): Claim {
  return {
    claim_id: "CLM-1001",
    status: "waiting",
    attempts: 0,
    thread_id: null,
    decision: null,
    sign_off: null,
    payment: null,
    policy_id: "POL-2001",
    customer_id: "CUS-3001",
    customer_name: "Maya Patel",
    claim_type: "trip_delay",
    submitted_on: "2026-06-24",
    incident_date: "2026-06-18",
    incident_location: "Rome, Italy",
    summary: "Flight home canceled",
    story: "My flight home from Rome was canceled.",
    items: [{ description: "Airport hotel", category: "hotel", amount: 245 }],
    amount_claimed: 245,
    documents: [
      { name: "Hotel receipt", type: "receipt", content: "Total paid: $245." },
    ],
    ...overrides,
  };
}
