import { test, expect } from "@playwright/test";
test("named-route setting, selected route and read-only restoration", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page
    .locator(".agent-item")
    .filter({ hasText: "Plan notebook" })
    .click();
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByLabel("Enable PlanCat").uncheck();
  await page.getByLabel("Enable Reasoning Router").check();
  await expect(
    page.getByText("Router output format: named routes."),
  ).toBeVisible();
  await expect(page.getByLabel("Router implementation")).toHaveCount(0);
  await page.getByRole("button", { name: "Apply preferences" }).click();
  await page.getByLabel("New chat recording").selectOption("full");
  const input = page.getByRole("textbox", { name: "Message", exact: true });
  await input.fill("hello");
  await input.press("Enter");
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await page.locator(".router-card > summary").click();
  await expect(page.locator(".router-card")).toContainText("thinking_off");
  await expect(page.locator(".router-card")).toContainText(
    "Applied executor thinking: off",
  );
  const id = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  await page.reload();
  await expect(page.locator(".historical-label").first()).toBeVisible();
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await page.locator(".router-card > summary").click();
  await expect(page.locator(".router-card")).toContainText("thinking_off");
  await page.request.delete(`/api/sessions/${id}`);
});
