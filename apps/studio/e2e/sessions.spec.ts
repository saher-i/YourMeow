import { test, expect } from "@playwright/test";
test("full recording survives reload, restores tool cards and traces, exports, renames and deletes", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page.getByLabel("New chat recording").selectOption("full");
  await page.getByRole("textbox", { name: "Message" }).fill("two tools");
  await page.getByRole("textbox", { name: "Message" }).press("Enter");
  await expect(page.locator(".tool-card")).toHaveCount(2);
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeVisible();
  const id = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  expect(id).toBeTruthy();
  await page.reload();
  await expect(page.locator(".tool-card")).toHaveCount(2);
  await expect(
    page.locator(".tool-card").first().locator(".tool-state"),
  ).toHaveText("Completed");
  await expect(page.locator(".historical-label")).toContainText(
    "Recorded historical run",
  );
  await page.locator(".tool-card").first().locator("summary").click();
  await expect(page.locator(".tool-card").first()).toContainText('"sum": 5');
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await expect(
    page.getByRole("complementary", { name: "Run details" }),
  ).toContainText("Tool completed");
  await page.screenshot({
    path: "../../docs/screenshots/m4-restored-trace.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Close trace" }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Open workspace sidebar" }).click();
  await expect(page.locator(".saved-session-open")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: "../../docs/screenshots/m4-mobile-saved.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Close workspace sidebar" }).click();
  await page.setViewportSize({ width: 1280, height: 900 });
  const exported = await page.request.get(`/api/sessions/${id}/export`);
  expect((await exported.json()).runs[0].tool_executions).toHaveLength(2);
  await page.getByRole("textbox", { name: "Message" }).fill("remember");
  await page.getByRole("textbox", { name: "Message" }).press("Enter");
  await expect(page.locator(".markdown").last()).toContainText(
    "two tools | remember",
  );
  page.once("dialog", (d) => d.accept("Recorded notebook"));
  await page.getByRole("button", { name: /Rename Untitled/ }).click();
  await expect(page.locator(".saved-session-open")).toContainText(
    "Recorded notebook",
  );
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await page.screenshot({
    path: "../../docs/screenshots/m4-saved-sidebar-dark.png",
    fullPage: true,
  });
  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Delete Recorded notebook" }).click();
  await expect(page.locator(".saved-session")).toHaveCount(0);
  expect((await page.request.get(`/api/sessions/${id}`)).status()).toBe(404);
});
test("metadata recording is view-only on reload; temporary conversations are absent from storage", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page.getByLabel("New chat recording").selectOption("metadata");
  await page.getByRole("textbox", { name: "Message" }).fill("not saved");
  await page.getByRole("textbox", { name: "Message" }).press("Enter");
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeVisible();
  const id = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  await page.reload();
  await expect(page.getByRole("textbox", { name: "Message" })).toBeDisabled();
  await expect(
    page.getByText(/Complete original context was not retained/),
  ).toBeVisible();
  const data = await (
    await page.request.get(`/api/sessions/${id}/export`)
  ).text();
  expect(data).not.toContain("not saved");
  await page.getByLabel("New chat recording").selectOption("off");
  await page.getByRole("button", { name: "New chat", exact: true }).click();
  await expect(page.getByRole("textbox", { name: "Message" })).toBeEnabled();
  await page.getByRole("textbox", { name: "Message" }).fill("temporary");
  await page.getByRole("textbox", { name: "Message" }).press("Enter");
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeVisible();
  const saved = await (await page.request.get("/api/sessions")).json();
  expect(
    saved.items.every(
      (s: { recording_mode: string }) => s.recording_mode !== "off",
    ),
  ).toBeTruthy();
});
