import { test, expect } from "@playwright/test";

test("cache provenance and delayed acknowledgment survive full-recording refresh", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page
    .locator(".agent-item")
    .filter({ hasText: "Cache notebook" })
    .click();
  await page.getByLabel("New chat recording").selectOption("full");
  const input = page.getByRole("textbox", { name: "Message", exact: true });
  await input.fill("cached greeting fixture");
  await input.press("Enter");
  await expect(page.locator(".markdown")).toHaveText("Reviewed cached hello.");
  await expect(page.locator(".message-model")).toContainText("CacheCat");
  await expect(page.locator(".spoken-acknowledgement")).toHaveCount(0);
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await expect(page.getByText("CacheCat · hit", { exact: true })).toBeVisible();
  await expect(page.locator(".invocation-card")).toHaveCount(0);
  await page.getByText("CacheCat · hit", { exact: true }).click();
  await page.screenshot({
    path: "../../docs/screenshots/cachecat-exact-fixture.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Close trace" }).click();
  await input.fill("slow uncached fixture");
  await input.press("Enter");
  await expect(page.locator(".spoken-acknowledgement")).toContainText(
    "Let me review those terms.",
  );
  await expect(page.locator(".markdown")).toHaveCount(1);
  await page.screenshot({
    path: "../../docs/screenshots/contextual-acknowledgement-fixture.png",
    fullPage: true,
  });
  await expect(page.locator(".markdown").last()).toHaveText(
    "Final fixture answer.",
  );
  const sessionId = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  await page.reload();
  await expect(page.locator(".historical-label")).toHaveCount(2);
  await expect(page.locator(".spoken-acknowledgement")).toContainText(
    "Let me review those terms.",
  );
  await expect(page.locator(".message-model").first()).toContainText(
    "CacheCat",
  );
  await page.request.delete(`/api/sessions/${sessionId}`);
});
