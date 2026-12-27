import { Link } from "react-router";
import { api } from "./api";
import { formatDate, formatLabel, formatMoney, STATUSES } from "./format";
import { RunPanel } from "./RunPanel";
import { DecisionBadge, StatusBadge } from "./StatusBadge";
import { usePoll } from "./usePoll";

export function QueuePage() {
  const { data: claims, error } = usePoll(api.listClaims);

  if (!claims) {
    return error ? (
      <p role="alert">The queue could not be loaded: {error}</p>
    ) : (
      <p>Loading the queue...</p>
    );
  }

  return (
    <>
      <h1>Claims queue</h1>
      <ul className="counts" aria-label="Claims by status">
        {STATUSES.map((status) => (
          <li key={status} className="panel count">
            <span className="count-number">
              {claims.filter((claim) => claim.status === status).length}
            </span>
            <StatusBadge status={status} />
          </li>
        ))}
      </ul>
      <RunPanel
        waiting={claims.filter((claim) => claim.status === "waiting").length}
      />
      <section className="panel table-panel" aria-label="Claims">
        <table>
          <thead>
            <tr>
              <th scope="col">Claim</th>
              <th scope="col">Customer</th>
              <th scope="col">Type</th>
              <th scope="col">Summary</th>
              <th scope="col" className="num">
                Claimed
              </th>
              <th scope="col">Submitted</th>
              <th scope="col">Status</th>
              <th scope="col">Decision</th>
            </tr>
          </thead>
          <tbody>
            {claims.map((claim) => (
              <tr key={claim.claim_id}>
                <td className="nowrap">
                  <Link className="mono" to={`/claims/${claim.claim_id}`}>
                    {claim.claim_id}
                  </Link>
                </td>
                <td>{claim.customer_name}</td>
                <td>{formatLabel(claim.claim_type)}</td>
                <td className="summary">{claim.summary}</td>
                <td className="num mono">
                  {formatMoney(claim.amount_claimed)}
                </td>
                <td className="nowrap">{formatDate(claim.submitted_on)}</td>
                <td>
                  <StatusBadge status={claim.status} />
                </td>
                <td className="nowrap">
                  {claim.decision && (
                    <>
                      <DecisionBadge decision={claim.decision} />
                      {claim.decision === "approve" &&
                        claim.payout !== null && (
                          <span className="mono">
                            {" "}
                            {formatMoney(claim.payout)}
                          </span>
                        )}
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}
