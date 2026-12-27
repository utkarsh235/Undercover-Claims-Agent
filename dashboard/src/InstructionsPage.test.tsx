import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { InstructionsPage } from "./InstructionsPage";
import { stubFetch } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows both sets of instructions, read only", async () => {
  stubFetch({
    "GET /api/agent/instructions": {
      queue: "# Running the queue\n\nPlan.",
      claim: "# Working a claim\n\nDecide.",
    },
  });
  render(<InstructionsPage />);
  expect(screen.getByText("Loading the instructions...")).toBeDefined();
  expect(
    await screen.findByRole("heading", { name: "Agent instructions" }),
  ).toBeDefined();
  const queue = screen.getByRole("region", { name: "Running the queue" });
  expect(queue.textContent).toContain("# Running the queue\n\nPlan.");
  const claim = screen.getByRole("region", { name: "Working a claim" });
  expect(claim.textContent).toContain("# Working a claim\n\nDecide.");
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});

it("says when the instructions cannot be loaded", async () => {
  stubFetch({});
  render(<InstructionsPage />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The instructions could not be loaded: No stub for GET /api/agent/instructions",
  );
});
