import { api } from "./api";
import { usePoll } from "./usePoll";

export function InstructionsPage() {
  const { data, error } = usePoll(api.getInstructions, null);

  if (!data) {
    return error ? (
      <p role="alert">The instructions could not be loaded: {error}</p>
    ) : (
      <p>Loading the instructions...</p>
    );
  }

  return (
    <>
      <h1>Agent instructions</h1>
      <p className="muted">
        One run of the UnderCover Agent works the queue from the first set of
        instructions and hands each claim to a fresh agent, which works it from
        the second. They are read only.
      </p>
      <section className="panel" aria-labelledby="queue-instructions">
        <h2 id="queue-instructions">Running the queue</h2>
        <div className="instructions">{data.queue}</div>
      </section>
      <section className="panel" aria-labelledby="claim-instructions">
        <h2 id="claim-instructions">Working a claim</h2>
        <div className="instructions">{data.claim}</div>
      </section>
    </>
  );
}
