import { expect, test } from "@playwright/test";

test("the queue lists every claim and opens one", async ({ page }) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Claims queue" }),
  ).toBeVisible();
  await expect(page.getByRole("row")).toHaveCount(26);
  const row = page.getByRole("row", { name: /CLM-1002/ });
  await expect(row).toContainText("Waiting");
  await expect(row).toContainText("$1,150.00");
  await row.getByRole("link", { name: "CLM-1002" }).click();
  await expect(page).toHaveURL("/claims/CLM-1002");
});

test("the queue updates without a reload", async ({ page, request }) => {
  await page.goto("/");
  const row = page.getByRole("row", { name: /CLM-1004/ });
  await expect(row).toContainText("Waiting");
  const response = await request.post("/api/claims/CLM-1004/start", {
    data: { thread_id: "e2e-queue" },
  });
  expect(response.ok()).toBe(true);
  await expect(row).toContainText("In progress");
});

test("a claim that fails twice is left for a handler", async ({
  page,
  request,
}) => {
  await page.goto("/");
  const row = page.getByRole("row", { name: /CLM-1009/ });
  await expect(row).toContainText("Waiting");
  for (const thread_id of ["e2e-try-1", "e2e-try-2"]) {
    const url = "/api/claims/CLM-1009";
    expect(
      (await request.post(`${url}/start`, { data: { thread_id } })).ok(),
    ).toBe(true);
    const problem = "The agent stopped with an error (e2e)";
    expect(
      (
        await request.post(`${url}/release`, { data: { thread_id, problem } })
      ).ok(),
    ).toBe(true);
  }
  await expect(row).toContainText("Left for a handler");
  const counts = page.getByRole("list", { name: "Claims by status" });
  await expect(counts.getByRole("listitem").last()).toHaveText(
    "1Left for a handler",
  );
  await expect(
    page.getByRole("region", { name: "Run the queue" }),
  ).toContainText("No runs yet.");
});
