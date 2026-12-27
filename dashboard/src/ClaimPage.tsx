import { useCallback } from "react";
import { Link, useParams } from "react-router";
import { ActivityTimeline } from "./ActivityTimeline";
import { api } from "./api";
import { DecisionPanel } from "./DecisionPanel";
import { formatDate, formatLabel, formatMoney } from "./format";
import { StatusBadge } from "./StatusBadge";
import type { Claim, Step } from "./types";
import { usePoll } from "./usePoll";

function ClaimDetails({ claim }: Readonly<{ claim: Claim }>) {
  return (
    <section className="panel" aria-label="The claim">
      <h2>The claim</h2>
      <p>{claim.story}</p>
      <table className="items">
        <thead>
          <tr>
            <th scope="col">Item</th>
            <th scope="col">Category</th>
            <th scope="col" className="num">
              Amount
            </th>
          </tr>
        </thead>
        <tbody>
          {claim.items.map((item) => (
            <tr key={item.description}>
              <td>{item.description}</td>
              <td>{formatLabel(item.category)}</td>
              <td className="num mono">{formatMoney(item.amount)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row" colSpan={2}>
              Claimed
            </th>
            <td className="num mono">{formatMoney(claim.amount_claimed)}</td>
          </tr>
        </tfoot>
      </table>
      <h3>Documents</h3>
      {claim.documents.map((document) => (
        <details key={document.name} className="document">
          <summary>
            {document.name}{" "}
            <span className="muted">({formatLabel(document.type)})</span>
          </summary>
          <p>{document.content}</p>
        </details>
      ))}
    </section>
  );
}

function PolicyDetails({ policyId }: Readonly<{ policyId: string }>) {
  const load = useCallback(() => api.getPolicy(policyId), [policyId]);
  const { data: policy } = usePoll(load, null);
  if (!policy) return null;
  return (
    <section className="panel" aria-label="Policy">
      <h2>
        Policy <span className="mono">{policy.policy_id}</span>
      </h2>
      <dl className="facts">
        <dt>Plan</dt>
        <dd>{formatLabel(policy.plan)}</dd>
        <dt>Add-ons</dt>
        <dd>
          {policy.add_ons.length
            ? policy.add_ons.map(formatLabel).join(", ")
            : "None"}
        </dd>
        <dt>Trip</dt>
        <dd>
          {policy.trip.destination}, {formatDate(policy.trip.departs_on)} to{" "}
          {formatDate(policy.trip.returns_on)}
        </dd>
        <dt>Trip cost</dt>
        <dd className="mono">{formatMoney(policy.trip.trip_cost)}</dd>
        <dt>Travelers</dt>
        <dd>{policy.travelers.join(", ")}</dd>
        <dt>Bought</dt>
        <dd>
          {formatDate(policy.purchased_on)} through {policy.sold_through}
        </dd>
      </dl>
    </section>
  );
}

function EarlierClaims({ customerId }: Readonly<{ customerId: string }>) {
  const load = useCallback(
    () => api.listCustomerClaims(customerId),
    [customerId],
  );
  const { data: claims } = usePoll(load, null);
  if (!claims) return null;
  return (
    <section className="panel" aria-label="Earlier claims">
      <h2>Earlier claims</h2>
      {claims.length === 0 ? (
        <p className="muted">No earlier claims.</p>
      ) : (
        <ul className="history">
          {claims.map((earlier) => (
            <li key={earlier.claim_id}>
              <span className="mono">{earlier.claim_id}</span>{" "}
              {formatDate(earlier.filed_on)}: {earlier.summary}.{" "}
              {formatLabel(earlier.outcome)}, paid{" "}
              <span className="mono">{formatMoney(earlier.amount_paid)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Reading({
  steps,
  threadId,
}: Readonly<{ steps: Step[]; threadId: string | null }>) {
  const reads = new Set(
    steps
      .filter((step) => step.kind === "read" && step.thread_id === threadId)
      .map((step) => step.content.split("\n", 1)[0]),
  );
  return (
    <section className="panel" aria-label="What the agent read">
      <h2>What the agent read</h2>
      {reads.size === 0 ? (
        <p className="muted">Nothing read yet.</p>
      ) : (
        <ul className="reading">
          {[...reads].map((name) => (
            <li key={name}>{name}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

function ClaimView({ claimId }: Readonly<{ claimId: string }>) {
  const loadClaim = useCallback(() => api.getClaim(claimId), [claimId]);
  const loadSteps = useCallback(() => api.listSteps(claimId), [claimId]);
  const { data: claim, error, refresh } = usePoll(loadClaim);
  const { data: steps } = usePoll(loadSteps);

  if (!claim) {
    return error ? (
      <p role="alert">This claim could not be loaded: {error}</p>
    ) : (
      <p>Loading the claim...</p>
    );
  }

  return (
    <>
      <p>
        <Link to="/">Back to the queue</Link>
      </p>
      <div className="claim-title">
        <span className="mono">{claim.claim_id}</span>
        <StatusBadge status={claim.status} />
      </div>
      <h1>{claim.summary}</h1>
      <p className="muted">
        {claim.customer_name}, {formatLabel(claim.claim_type)}. Incident on{" "}
        {formatDate(claim.incident_date)} in {claim.incident_location}.
        Submitted {formatDate(claim.submitted_on)}.
      </p>
      <div className="claim-grid">
        <div className="column">
          <ClaimDetails claim={claim} />
          <PolicyDetails policyId={claim.policy_id} />
          <EarlierClaims customerId={claim.customer_id} />
        </div>
        <div className="column">
          <DecisionPanel claim={claim} onChange={refresh} />
          <Reading steps={steps ?? []} threadId={claim.thread_id} />
          <section className="panel" aria-label="Agent activity">
            <h2>Agent activity</h2>
            <ActivityTimeline steps={steps ?? []} />
          </section>
        </div>
      </div>
    </>
  );
}

// Keyed by the claim id, so moving to another claim starts from a clean state
// and never shows the last claim's data under the new one's id.
export function ClaimPage() {
  const { claimId = "" } = useParams();
  return <ClaimView key={claimId} claimId={claimId} />;
}
