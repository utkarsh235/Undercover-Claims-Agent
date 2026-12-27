import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SignOffForm } from "./SignOffForm";
import { stubFetch } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const handlers = [
  {
    handler_id: "HND-01",
    name: "Dana Whitfield",
    role: "Senior Claims Handler",
  },
  { handler_id: "HND-02", name: "Marcus Oyelaran", role: "Claims Handler" },
];

function renderForm(onSignedOff = vi.fn()) {
  render(
    <SignOffForm claimId="CLM-1003" payout={3750} onSignedOff={onSignedOff} />,
  );
  return onSignedOff;
}

it("signs off as the chosen handler", async () => {
  const fetchMock = stubFetch({
    "GET /api/handlers": handlers,
    "POST /api/claims/CLM-1003/sign-off": { claim_id: "CLM-1003" },
  });
  const onSignedOff = renderForm();
  const button = await screen.findByRole("button", {
    name: "Sign off and pay $3,750.00",
  });
  expect(button).toHaveProperty("disabled", true);
  expect(
    screen.getAllByRole("option").map((option) => option.textContent),
  ).toEqual(["Choose a handler", "Dana Whitfield", "Marcus Oyelaran"]);

  fireEvent.change(screen.getByLabelText("Signed off by"), {
    target: { value: "HND-02" },
  });
  fireEvent.click(button);
  expect(button).toHaveProperty("disabled", true);
  await vi.waitFor(() => {
    expect(onSignedOff).toHaveBeenCalled();
  });
  expect(fetchMock).toHaveBeenLastCalledWith(
    "/api/claims/CLM-1003/sign-off",
    expect.objectContaining({
      body: JSON.stringify({ handler_id: "HND-02" }),
    }),
  );
});

it("says when the sign-off does not go through", async () => {
  stubFetch({ "GET /api/handlers": handlers });
  const onSignedOff = renderForm();
  fireEvent.change(await screen.findByLabelText("Signed off by"), {
    target: { value: "HND-01" },
  });
  fireEvent.click(screen.getByRole("button"));
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The sign-off did not go through: No stub for POST /api/claims/CLM-1003/sign-off",
  );
  expect(screen.getByRole("button")).toHaveProperty("disabled", false);
  expect(onSignedOff).not.toHaveBeenCalled();
});
