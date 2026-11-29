import { test, expect } from "@playwright/test";
test("structured strategy, tool correlation, historical schema and native switch preserve context", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page.getByLabel("New chat recording").selectOption("full");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByLabel("Tool calling strategy").selectOption("structured");
  await page.getByRole("button", { name: "Apply preferences" }).click();
  const input = page.getByRole("textbox", { name: "Message" });
  await input.fill("two tools");
  await input.press("Enter");
  await expect(page.locator(".tool-card")).toHaveCount(2);
  await expect(page.locator(".tool-card .tool-state").first()).toContainText(
    "Completed",
  );
  // Tool completion precedes final response/session context commit.
  await expect(page.locator(".markdown").last()).toContainText(
    "The tool returned",
  );
  await expect(
    page.getByRole("button", { name: "Stop generation" }),
  ).toHaveCount(0);
  await page.reload();
  await expect(page.locator(".tool-card")).toHaveCount(2);
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await page
    .locator(".invocation-card")
    .first()
    .locator("summary")
    .first()
    .click();
  await expect(
    page.getByText("Structured action schema", { exact: true }).first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Close trace" }).click();
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(page.getByLabel("Tool calling strategy")).toHaveValue(
    "structured",
  );
  await page.getByLabel("Tool calling strategy").selectOption("native");
  await page.getByRole("button", { name: "Apply preferences" }).click();
  await input.fill("remember");
  await input.press("Enter");
  await expect(page.locator(".markdown").last()).toContainText(
    "two tools | remember",
  );
  const sid = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  if (sid) await page.request.delete(`/api/sessions/${sid}`);
});

test("streams a provisional draft, discards it on cancel and replaces it once on completion", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  const input = page.getByRole("textbox", { name: "Message" });
  await input.fill("stream fixture");
  await input.press("Enter");
  await expect(
    page.getByText("Streaming draft · awaiting validation"),
  ).toBeVisible();
  await expect(page.locator(".streaming-draft")).toContainText("Hello");
  await page.getByRole("button", { name: "Stop generation" }).click();
  await expect(page.locator(".interrupted")).toContainText("Run cancelled");
  await expect(page.locator(".streaming-draft")).toHaveCount(0);
  await input.fill("stream fixture");
  await input.press("Enter");
  await expect(
    page.getByText("Streaming draft · awaiting validation"),
  ).toBeVisible();
  await expect(page.locator(".markdown").last()).toHaveText("Hello streamed.");
  await expect(page.locator(".streaming-draft")).toHaveCount(0);
});
