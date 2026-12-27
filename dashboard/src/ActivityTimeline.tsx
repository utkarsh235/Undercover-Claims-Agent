import { formatTime } from "./format";
import type { Step, StepKind } from "./types";

const KIND_LABELS: Record<StepKind, string> = {
  notice: "Note",
  tool_call: "Calls",
  tool_result: "Reply",
  message: "Agent",
  read: "Read",
};

function StepContent({ step }: Readonly<{ step: Step }>) {
  if (step.kind === "read") {
    const name = step.content.split("\n", 1)[0];
    return (
      <details>
        <summary>{name}</summary>
        <pre>{step.content.slice(name.length).trim()}</pre>
      </details>
    );
  }
  if (step.kind === "tool_result") {
    const name = step.content.split(":", 1)[0];
    return (
      <details>
        <summary>{name} replied</summary>
        <pre>{step.content.slice(name.length + 2)}</pre>
      </details>
    );
  }
  if (step.kind === "tool_call") {
    return <code className="step-call">{step.content}</code>;
  }
  return <p>{step.content}</p>;
}

export function ActivityTimeline({ steps }: Readonly<{ steps: Step[] }>) {
  if (steps.length === 0) {
    return <p className="muted">No activity yet.</p>;
  }
  return (
    <ol className="timeline">
      {steps.map((step) => (
        <li key={step.step_id} className={`step step-${step.kind}`}>
          <span className="step-time mono">{formatTime(step.created_at)}</span>
          <span className="step-kind">{KIND_LABELS[step.kind]}</span>
          <div className="step-content">
            <StepContent step={step} />
          </div>
        </li>
      ))}
    </ol>
  );
}
