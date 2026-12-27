import type {
  AgentInstructions,
  Claim,
  ClaimSummary,
  Handler,
  Policy,
  PreviousClaim,
  Run,
  Step,
} from "./types";

// The backend's reason for a refusal, or a plain message when the reply has
// none, such as a proxy's error page.
async function reasonFor(response: Response): Promise<string> {
  const fallback = `The request failed (${String(response.status)})`;
  try {
    const body = (await response.json()) as { detail?: unknown };
    return typeof body.detail === "string" ? body.detail : fallback;
  } catch {
    return fallback;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init);
  if (!response.ok) throw new Error(await reasonFor(response));
  return (await response.json()) as T;
}

function post<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export const api = {
  listClaims: () => request<ClaimSummary[]>("/claims"),
  getClaim: (claimId: string) => request<Claim>(`/claims/${claimId}`),
  listSteps: (claimId: string) => request<Step[]>(`/claims/${claimId}/steps`),
  getPolicy: (policyId: string) => request<Policy>(`/policies/${policyId}`),
  listCustomerClaims: (customerId: string) =>
    request<PreviousClaim[]>(`/customers/${customerId}/claims`),
  listHandlers: () => request<Handler[]>("/handlers"),
  getInstructions: () => request<AgentInstructions>("/agent/instructions"),
  startAgentRun: (claimId: string) =>
    post<{ thread_id: string }>(`/claims/${claimId}/runs`, {}),
  signOff: (claimId: string, handlerId: string) =>
    post<Claim>(`/claims/${claimId}/sign-off`, { handler_id: handlerId }),
  listRuns: () => request<Run[]>("/runs"),
  startQueueRun: (maxClaims: number) =>
    post<Run>("/runs", { max_claims: maxClaims }),
};
