import { expect, test } from "@playwright/test";

const BLOCKED =
  "Payment blocked: a payout over $1,000 needs a handler's sign-off.";

test("a large payout waits for a handler to sign off", async ({
  page,
  request,
}) => {
  const claimUrl = "/api/claims/CLM-1003";
  expect(
    (
      await request.post(`${claimUrl}/start`, {
        data: { thread_id: "e2e-sign-off" },
      })
    ).ok(),
  ).toBe(true);
  const decision = await request.post(`${claimUrl}/decision`, {
    data: {
      decision: "approve",
      payout: 3750,
      reason: "A test decision over the approval limit.",
      policy_section: "Section 7, Emergency Medical",
    },
  });
  expect(decision.ok()).toBe(true);
  const payment = await request.post(`${claimUrl}/payments`, {
    data: { amount: 3750 },
  });
  expect(payment.status()).toBe(409);
  expect(await payment.json()).toEqual({ detail: BLOCKED });

  await page.goto("/");
  await expect(page.getByRole("row", { name: /CLM-1003/ })).toContainText(
    "Waiting for sign-off",
  );
  await page.getByRole("link", { name: "CLM-1003" }).click();

  const panel = page.getByRole("region", { name: "Decision" });
  await expect(panel).toContainText(
    "The payment waits for a handler's sign-off.",
  );
  await panel.getByLabel("Signed off by").selectOption({
    label: "Dana Whitfield",
  });
  await panel
    .getByRole("button", { name: "Sign off and pay $3,750.00" })
    .click();

  await expect(panel).toContainText("Paid $3,750.00");
  await expect(panel).toContainText("Signed off by Dana Whitfield");
  await expect(panel.getByRole("button")).toHaveCount(0);
  await expect(page.getByText("Decided").first()).toBeVisible();
});
