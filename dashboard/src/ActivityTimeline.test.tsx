import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ActivityTimeline } from "./ActivityTimeline";
import type { Step, StepKind } from "./types";

afterEach(cleanup);

function step(step_id: number, kind: StepKind, content: string): Step {
  return {
    step_id,
    kind,
    content,
    thread_id: "t-1",
    created_at: "2026-11-14T07:47:13+00:00",
  };
}

it("says when there is no activity", () => {
  render(<ActivityTimeline steps={[]} />);
  expect(screen.getByText("No activity yet.")).toBeDefined();
});

it("shows a section the agent read, folded away", () => {
  render(
    <ActivityTimeline
      steps={[
        step(
          1,
          "read",
          "Claims manual, 9. Repeat claims\n\n## 9. Repeat claims\n\nBefore deciding",
        ),
      ]}
    />,
  );
  const item = screen.getByRole("listitem");
  expect(item.textContent).toContain("Read");
  expect(screen.getByText("Claims manual, 9. Repeat claims")).toBeDefined();
  expect(item.querySelector("pre")?.textContent).toBe(
    "## 9. Repeat claims\n\nBefore deciding",
  );
  expect(item.querySelector("details")?.open).toBe(false);
});

it("shows each kind of step", () => {
  render(
    <ActivityTimeline
      steps={[
        step(1, "notice", "Read the instructions and the policy wording"),
        step(2, "tool_call", 'get_claim {"claim_id": "CLM-1001"}'),
        step(3, "tool_result", 'get_claim: {"claim_id":"CLM-1001"}'),
        step(4, "message", "Approved CLM-1001 for $420.00."),
      ]}
    />,
  );
  const items = screen.getAllByRole("listitem");
  expect(items).toHaveLength(4);
  expect(items[0].textContent).toContain("Note");
  expect(items[0].textContent).toContain(
    "Read the instructions and the policy wording",
  );
  expect(items[1].textContent).toContain("Calls");
  expect(screen.getByText('get_claim {"claim_id": "CLM-1001"}')).toBeDefined();
  expect(items[2].textContent).toContain("Reply");
  expect(screen.getByText("get_claim replied")).toBeDefined();
  expect(items[2].querySelector("pre")?.textContent).toBe(
    '{"claim_id":"CLM-1001"}',
  );
  expect(items[2].querySelector("details")?.open).toBe(false);
  expect(items[3].textContent).toContain("Agent");
  expect(items[3].textContent).toMatch(/\d{1,2}:\d{2}:13\s(AM|PM)/);
});
