import { useState } from "react";
import { api } from "./api";
import { errorMessage, formatTime, RUN_LABELS, TODO_LABELS } from "./format";
import type { Run } from "./types";
import { usePoll } from "./usePoll";

function RunDetails({ run }: Readonly<{ run: Run }>) {
  const ended = run.finished_at ? `, ended ${formatTime(run.finished_at)}` : "";
  return (
    <div className="run">
      <p className="run-head">
        <span className={`badge run-${run.status}`}>
          {RUN_LABELS[run.status]}
        </span>
        <span className="muted">
          Started {formatTime(run.started_at)}
          {ended}. {run.claim_ids.length} of {run.max_claims} claims taken.
        </span>
      </p>
      <h3>To-do list</h3>
      {run.todos.length === 0 ? (
        <p className="muted">No to-do list yet.</p>
      ) : (
        <ol className="todos" aria-label="To-do list">
          {run.todos.map((todo) => (
            <li key={todo.content} className="todo">
              <span className={`badge todo-${todo.status}`}>
                {TODO_LABELS[todo.status]}
              </span>
              <span>{todo.content}</span>
            </li>
          ))}
        </ol>
      )}
      {run.summary && (
        <>
          <h3>{run.status === "failed" ? "What went wrong" : "Summary"}</h3>
          <p className="run-summary">{run.summary}</p>
        </>
      )}
    </div>
  );
}

export function RunPanel({ waiting }: Readonly<{ waiting: number }>) {
  const { data: runs, refresh } = usePoll(api.listRuns);
  const [maxClaims, setMaxClaims] = useState<number>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  if (!runs) return null;
  const current = runs.at(0);
  const running = current?.status === "running";
  const cap = maxClaims ?? Math.max(waiting, 1);

  function start() {
    setBusy(true);
    setError(undefined);
    api.startQueueRun(cap).then(
      () => {
        setBusy(false);
        refresh();
      },
      (reason: unknown) => {
        setError(errorMessage(reason));
        setBusy(false);
      },
    );
  }

  return (
    <section className="panel run-panel" aria-label="Run the queue">
      <h2>Run the queue</h2>
      <form
        className="run-form"
        onSubmit={(event) => {
          event.preventDefault();
          start();
        }}
      >
        <label htmlFor="max-claims">Claims to work</label>
        <input
          id="max-claims"
          type="number"
          min={1}
          value={cap}
          onChange={(event) => {
            setMaxClaims(Number(event.target.value));
          }}
        />
        <button
          className="button"
          type="submit"
          disabled={busy || running || waiting === 0 || cap < 1}
        >
          Run the queue
        </button>
        {running && <span className="muted">A run is in progress.</span>}
        {error && <p role="alert">The run did not start: {error}</p>}
      </form>
      {current ? (
        <RunDetails run={current} />
      ) : (
        <p className="muted">No runs yet.</p>
      )}
    </section>
  );
}
