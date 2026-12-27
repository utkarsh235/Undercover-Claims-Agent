import { expect, test } from "@playwright/test";

test("a claim shows in full with its policy", async ({ page }) => {
  await page.goto("/claims/CLM-1006");
  await expect(
    page.getByRole("heading", {
      name: "Hit by a falling coconut while reading under a palm tree",
    }),
  ).toBeVisible();
  const claim = page.getByRole("region", { name: "The claim" });
  await expect(claim).toContainText("Clinic examination and shoulder X-ray");
  await expect(claim).toContainText("Prescription painkillers");
  await claim.getByText("Clinic bill and report").click();
  const policy = page.getByRole("region", { name: "Policy" });
  await expect(policy).toContainText("First");
  await expect(policy).toContainText("Bentota, Sri Lanka");
  await expect(
    page.getByRole("region", { name: "Earlier claims" }),
  ).toContainText("No earlier claims.");
  await expect(
    page.getByRole("button", { name: "Run the agent" }),
  ).toBeVisible();
});

test("the agent's steps and decision appear as it works", async ({
  page,
  request,
}) => {
  const claimUrl = "/api/claims/CLM-1001";
  const thread = { thread_id: "e2e-claim" };
  await page.goto("/claims/CLM-1001");
  await expect(
    page.getByRole("region", { name: "Earlier claims" }),
  ).toContainText("CLM-0412");
  const activity = page.getByRole("region", { name: "Agent activity" });
  await expect(activity).toContainText("No activity yet.");

  expect((await request.post(`${claimUrl}/start`, { data: thread })).ok()).toBe(
    true,
  );
  for (const [kind, content] of [
    ["notice", "Read the instructions and the policy wording"],
    ["tool_call", 'get_claim {"claim_id": "CLM-1001"}'],
  ]) {
    await request.post(`${claimUrl}/steps`, {
      data: { ...thread, kind, content },
    });
  }
  await expect(page.getByText("In progress").first()).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Run the agent" }),
  ).toBeHidden();
  await expect(activity).toContainText(
    "Read the instructions and the policy wording",
  );
  await expect(activity).toContainText('get_claim {"claim_id": "CLM-1001"}');

  const decision = await request.post(`${claimUrl}/decision`, {
    data: {
      decision: "approve",
      payout: 420,
      reason: "A test decision for the dashboard.",
      policy_section: "Section 3, Trip Delay",
    },
  });
  expect(decision.ok()).toBe(true);
  expect(
    (
      await request.post(`${claimUrl}/payments`, { data: { amount: 420 } })
    ).ok(),
  ).toBe(true);

  const panel = page.getByRole("region", { name: "Decision" });
  await expect(page.getByText("Decided").first()).toBeVisible();
  await expect(panel).toContainText("Approve");
  await expect(panel).toContainText("$420.00");
  await expect(panel).toContainText("A test decision for the dashboard.");
  await expect(panel).toContainText("Policy: Section 3, Trip Delay");
  await expect(panel).toContainText("Paid $420.00");
});

test("the sections the agent read are shown on the claim", async ({
  page,
  request,
}) => {
  const claimUrl = "/api/claims/CLM-1005";
  const thread = { thread_id: "e2e-read" };
  await page.goto("/claims/CLM-1005");
  const reading = page.getByRole("region", { name: "What the agent read" });
  await expect(reading).toContainText("Nothing read yet.");

  expect((await request.post(`${claimUrl}/start`, { data: thread })).ok()).toBe(
    true,
  );
  const name = "Claims manual, 7. Interpretation notes";
  await request.post(`${claimUrl}/steps`, {
    data: {
      ...thread,
      kind: "read",
      content: `${name}\n\n## 7. Interpretation notes\n\nWild animals.`,
    },
  });
  await expect(reading.getByRole("listitem")).toHaveText([name]);
  const activity = page.getByRole("region", { name: "Agent activity" });
  await expect(activity).toContainText("Read");
  await activity.getByText(name).click();
  await expect(activity).toContainText("Wild animals.");
});
