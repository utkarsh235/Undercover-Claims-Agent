import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ErrorBoundary } from "./ErrorBoundary";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function Broken(): never {
  throw new Error("bad data");
}

it("shows its page when nothing goes wrong", () => {
  render(
    <ErrorBoundary>
      <p>The queue</p>
    </ErrorBoundary>,
  );
  expect(screen.getByText("The queue")).toBeDefined();
});

it("keeps a page's error from blanking the dashboard, and logs it", () => {
  const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
  render(
    <ErrorBoundary>
      <Broken />
    </ErrorBoundary>,
  );
  expect(screen.getByRole("alert").textContent).toBe(
    "Something went wrong on this page. Reload it to try again.",
  );
  expect(logged).toHaveBeenCalledWith(
    "The page failed to render",
    expect.objectContaining({ message: "bad data" }),
    expect.any(String),
  );
});
