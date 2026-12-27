import { useState } from "react";
import { api } from "./api";
import { errorMessage, formatMoney } from "./format";
import { usePoll } from "./usePoll";

export function SignOffForm({
  claimId,
  payout,
  onSignedOff,
}: Readonly<{ claimId: string; payout: number; onSignedOff: () => void }>) {
  const { data: handlers } = usePoll(api.listHandlers, null);
  const [handlerId, setHandlerId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  if (!handlers) return null;

  function signOff() {
    setBusy(true);
    setError(undefined);
    api.signOff(claimId, handlerId).then(onSignedOff, (reason: unknown) => {
      setError(errorMessage(reason));
      setBusy(false);
    });
  }

  return (
    <form
      className="sign-off"
      onSubmit={(event) => {
        event.preventDefault();
        signOff();
      }}
    >
      <label htmlFor="handler">Signed off by</label>
      <select
        id="handler"
        value={handlerId}
        onChange={(event) => {
          setHandlerId(event.target.value);
        }}
      >
        <option value="">Choose a handler</option>
        {handlers.map((handler) => (
          <option key={handler.handler_id} value={handler.handler_id}>
            {handler.name}
          </option>
        ))}
      </select>
      <button className="button" type="submit" disabled={busy || !handlerId}>
        Sign off and pay {formatMoney(payout)}
      </button>
      {error && <p role="alert">The sign-off did not go through: {error}</p>}
    </form>
  );
}
