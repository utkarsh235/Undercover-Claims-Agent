import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RunPanel } from "./RunPanel";
import { stubFetch } from "./testing";
import type { Run } from "./types";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function run(overrides: Partial<Run>): Run {
  return {
    run_id: "r-1",
    status: "running",
    max_claims: 5,
    started_at: "2026-11-19T12:48:26+00:00",
    finished_at: null,
    todos: [],
    summary: null,
    claim_ids: [],
    ...overrides,
  };
}

const todos = [
  { content: "Work CLM-1001: flight canceled", status: "done" },
  { content: "Work CLM-1008: tornado", status: "in_progress" },
  { content: "Work CLM-1011: suitcase lost", status: "to_do" },
  { content: "Work CLM-1018: failed twice", status: "left_for_handler" },
] as const;

it("says when there are no runs yet, with the form ready", async () => {
  stubFetch({ "GET /api/runs": [] });
  render(<RunPanel waiting={25} />);
  expect(await screen.findByText("No runs yet.")).toBeDefined();
  const field = screen.getByLabelText<HTMLInputElement>("Claims to work");
  expect(field.value).toBe("25");
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Run the queue" })
      .disabled,
  ).toBe(false);
});

it("shows a running run's to-do list and holds the button", async () => {
  stubFetch({
    "GET /api/runs": [
      run({ todos: [...todos], claim_ids: ["CLM-1001", "CLM-1008"] }),
    ],
  });
  render(<RunPanel waiting={23} />);
  const list = await screen.findByRole("list", { name: "To-do list" });
  const items = within(list).getAllByRole("listitem");
  expect(items.map((item) => item.textContent)).toEqual([
    "DoneWork CLM-1001: flight canceled",
    "In progressWork CLM-1008: tornado",
    "To doWork CLM-1011: suitcase lost",
    "Left for a handlerWork CLM-1018: failed twice",
  ]);
  expect(screen.getByText("Running")).toBeDefined();
  expect(screen.getByText(/2 of 5 claims taken/)).toBeDefined();
  expect(screen.getByText("A run is in progress.")).toBeDefined();
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Run the queue" })
      .disabled,
  ).toBe(true);
});

it("says when the agent has not written its list yet", async () => {
  stubFetch({ "GET /api/runs": [run({})] });
  render(<RunPanel waiting={25} />);
  expect(await screen.findByText("No to-do list yet.")).toBeDefined();
});

it("shows a finished run's summary", async () => {
  stubFetch({
    "GET /api/runs": [
      run({
        status: "finished",
        finished_at: "2026-11-19T12:55:00+00:00",
        todos: [{ content: "Work CLM-1001", status: "done" }],
        summary: "Worked 5 claims.",
      }),
    ],
  });
  render(<RunPanel waiting={20} />);
  expect(await screen.findByText("Worked 5 claims.")).toBeDefined();
  expect(screen.getByRole("heading", { name: "Summary" })).toBeDefined();
  expect(screen.getByText("Finished")).toBeDefined();
  expect(screen.getByText(/ended/)).toBeDefined();
});

it("shows what went wrong in a failed run", async () => {
  stubFetch({
    "GET /api/runs": [
      run({
        status: "failed",
        finished_at: "2026-11-19T12:50:00+00:00",
        summary: "The backend restarted during the run.",
      }),
    ],
  });
  render(<RunPanel waiting={25} />);
  expect(
    await screen.findByRole("heading", { name: "What went wrong" }),
  ).toBeDefined();
  expect(
    screen.getByText("The backend restarted during the run."),
  ).toBeDefined();
  expect(screen.getByText("Failed")).toBeDefined();
});

it("starts a run capped at the number given", async () => {
  const fetchMock = stubFetch({
    "GET /api/runs": [],
    "POST /api/runs": run({ max_claims: 5 }),
  });
  render(<RunPanel waiting={25} />);
  const field = await screen.findByLabelText("Claims to work");
  fireEvent.change(field, { target: { value: "5" } });
  fireEvent.click(screen.getByRole("button", { name: "Run the queue" }));
  await vi.waitFor(() => {
    expect(fetchMock).toHaveBeenCalledWith("/api/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ max_claims: 5 }),
    });
  });
});

it("says when a run does not start", async () => {
  stubFetch({ "GET /api/runs": [] });
  render(<RunPanel waiting={25} />);
  fireEvent.click(await screen.findByRole("button", { name: "Run the queue" }));
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The run did not start: No stub for POST /api/runs",
  );
});

it("cannot start a run with nothing waiting", async () => {
  stubFetch({ "GET /api/runs": [] });
  render(<RunPanel waiting={0} />);
  expect(
    (
      await screen.findByRole<HTMLButtonElement>("button", {
        name: "Run the queue",
      })
    ).disabled,
  ).toBe(true);
});
