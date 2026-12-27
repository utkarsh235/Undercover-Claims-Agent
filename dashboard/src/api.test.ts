import { afterEach, expect, it, vi } from "vitest";
import { api } from "./api";
import { stubFetch } from "./testing";

afterEach(() => {
  vi.unstubAllGlobals();
});

it("reads from the backend", async () => {
  const fetchMock = stubFetch({
    "GET /api/claims": [],
    "GET /api/claims/CLM-1001": { claim_id: "CLM-1001" },
    "GET /api/claims/CLM-1001/steps": [],
    "GET /api/policies/POL-2001": { policy_id: "POL-2001" },
    "GET /api/customers/CUS-3001/claims": [],
    "GET /api/handlers": [],
    "GET /api/agent/instructions": { queue: "# Queue", claim: "# Claim" },
    "GET /api/runs": [],
  });
  expect(await api.listRuns()).toEqual([]);
  expect(await api.listClaims()).toEqual([]);
  expect(await api.getClaim("CLM-1001")).toEqual({ claim_id: "CLM-1001" });
  expect(await api.listSteps("CLM-1001")).toEqual([]);
  expect(await api.getPolicy("POL-2001")).toEqual({ policy_id: "POL-2001" });
  expect(await api.listCustomerClaims("CUS-3001")).toEqual([]);
  expect(await api.listHandlers()).toEqual([]);
  expect(await api.getInstructions()).toEqual({
    queue: "# Queue",
    claim: "# Claim",
  });
  expect(fetchMock).toHaveBeenCalledTimes(8);
});

it("writes to the backend as JSON", async () => {
  const fetchMock = stubFetch({
    "POST /api/claims/CLM-1001/runs": { thread_id: "t-1" },
    "POST /api/claims/CLM-1003/sign-off": { claim_id: "CLM-1003" },
    "POST /api/runs": { run_id: "r-1" },
  });
  expect(await api.startQueueRun(5)).toEqual({ run_id: "r-1" });
  expect(await api.startAgentRun("CLM-1001")).toEqual({ thread_id: "t-1" });
  await api.signOff("CLM-1003", "HND-01");
  expect(fetchMock).toHaveBeenLastCalledWith("/api/claims/CLM-1003/sign-off", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ handler_id: "HND-01" }),
  });
});

it("raises the backend's reason when a request fails", async () => {
  stubFetch({});
  await expect(api.getClaim("CLM-9999")).rejects.toThrow(
    "No stub for GET /api/claims/CLM-9999",
  );
});

it("raises a plain message when the backend gives no reason", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(Response.json({}, { status: 500 })),
  );
  await expect(api.listClaims()).rejects.toThrow("The request failed (500)");
});

it("raises a plain message when the reply is not JSON", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(new Response("<h1>Bad gateway</h1>", { status: 502 })),
  );
  await expect(api.listClaims()).rejects.toThrow("The request failed (502)");
});
