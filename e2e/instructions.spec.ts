import { expect, test } from "@playwright/test";

test("both sets of the agent's instructions are shown read only", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Agent instructions" }).click();
  await expect(page).toHaveURL("/instructions");
  await expect(
    page.getByRole("heading", { name: "Agent instructions" }),
  ).toBeVisible();
  const queue = page.getByRole("region", { name: "Running the queue" });
  await expect(queue).toContainText("You are the UnderCover Agent, running");
  await expect(queue).toContainText("work_claim");
  const claim = page.getByRole("region", { name: "Working a claim" });
  await expect(claim).toContainText("You are the UnderCover Agent.");
  await expect(claim).toContainText("read_section");
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(page.getByRole("button")).toHaveCount(0);
});
