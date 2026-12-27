import { useState } from "react";
import { api } from "./api";
import { errorMessage, formatDate, formatMoney } from "./format";
import { SignOffForm } from "./SignOffForm";
import { DecisionBadge } from "./StatusBadge";
import type { Claim } from "./types";

function RunButton({
  claimId,
  onStarted,
}: Readonly<{ claimId: string; onStarted: () => void }>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  function start() {
    setBusy(true);
    setError(undefined);
    api.startAgentRun(claimId).then(onStarted, (reason: unknown) => {
      setError(errorMessage(reason));
      setBusy(false);
    });
  }

  return (
    <>
      <button type="button" className="button" disabled={busy} onClick={start}>
        {busy ? "Starting the agent..." : "Run the agent"}
      </button>
      {error && <p role="alert">The agent could not start: {error}</p>}
    </>
  );
}

function PaymentLine({ claim }: Readonly<{ claim: Claim }>) {
  if (claim.payment) {
    return (
      <p>
        Paid <span className="mono">{formatMoney(claim.payment.amount)}</span>{" "}
        on {formatDate(claim.payment.paid_at.slice(0, 10))}
      </p>
    );
  }
  if (claim.status === "waiting_for_sign_off") {
    return <p>The payment waits for a handler&apos;s sign-off.</p>;
  }
  return <p>Not paid yet</p>;
}

export function DecisionPanel({
  claim,
  onChange,
}: Readonly<{ claim: Claim; onChange: () => void }>) {
  const decision = claim.decision;

  if (!decision) {
    return (
      <section className="panel" aria-label="Decision">
        <h2>Decision</h2>
        {claim.status === "in_progress" ? (
          <p>The agent is working on this claim. Its steps appear below.</p>
        ) : (
          <>
            <p>The agent has not decided this claim yet.</p>
            <RunButton claimId={claim.claim_id} onStarted={onChange} />
          </>
        )}
      </section>
    );
  }

  return (
    <section className="panel" aria-label="Decision">
      <h2>Decision</h2>
      <div className="decision-head">
        <DecisionBadge decision={decision.decision} />
        {decision.decision === "approve" && (
          <span className="payout mono">{formatMoney(decision.payout)}</span>
        )}
      </div>
      <p>{decision.reason}</p>
      <p className="muted">Policy: {decision.policy_section}</p>
      {decision.decision === "approve" && <PaymentLine claim={claim} />}
      {claim.sign_off && <p>Signed off by {claim.sign_off.handler_name}</p>}
      {claim.status === "waiting_for_sign_off" && (
        <SignOffForm
          claimId={claim.claim_id}
          payout={decision.payout}
          onSignedOff={onChange}
        />
      )}
    </section>
  );
}
