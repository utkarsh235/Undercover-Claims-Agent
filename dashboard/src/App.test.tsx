import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { stubFetch } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderAt(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

it("shows the queue on the home page", async () => {
  stubFetch({ "GET /api/claims": [] });
  renderAt("/");
  expect(screen.getByRole("link", { name: /UnderCover/ })).toBeDefined();
  expect(screen.getByRole("link", { name: "Queue" })).toBeDefined();
  expect(
    await screen.findByRole("heading", { name: "Claims queue" }),
  ).toBeDefined();
});

it("links to the agent's instructions", async () => {
  stubFetch({
    "GET /api/agent/instructions": { queue: "Plan.", claim: "Decide." },
  });
  renderAt("/instructions");
  expect(
    screen
      .getByRole("link", { name: "Agent instructions" })
      .getAttribute("href"),
  ).toBe("/instructions");
  expect(
    await screen.findByRole("heading", { name: "Agent instructions" }),
  ).toBeDefined();
});

it("says when a page does not exist", () => {
  renderAt("/nowhere");
  expect(screen.getByText("This page does not exist.")).toBeDefined();
});
