import { test, expect } from "@playwright/test";
test("consumer modes, private setup, plain replies and refresh restoration", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page.getByLabel("New chat recording").selectOption("full");
  await page
    .getByRole("button", { name: "Interactive notebook", exact: true })
    .click();
  await page.getByLabel("Conversation mode").selectOption("work");
  await expect(page.getByRole("textbox", { name: "Message" })).toBeDisabled();
  await page.getByLabel("Subject", { exact: true }).fill("Private exercise");
  await page.getByLabel("Authorized", { exact: true }).check();
  await page.getByRole("button", { name: "Review setup" }).click();
  await expect(page.getByRole("textbox", { name: "Message" })).toBeEnabled();
  await page.getByRole("textbox", { name: "Message" }).fill("hello");
  await page.getByRole("textbox", { name: "Message" }).press("Enter");
  await expect(page.locator(".spoken-response")).toContainText("hello");
  await expect(page.locator(".user-message .message-label")).toContainText(
    "Participant",
  );
  await page.reload();
  await expect(page.locator(".spoken-response")).toContainText("hello");
  await expect(page.locator(".interaction-panel")).toContainText("active");
  const sid = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  await page.screenshot({
    path: "../../docs/screenshots/m483-generic-restored.png",
    fullPage: true,
  });
  if (sid) await page.request.delete(`/api/sessions/${sid}`);
});
test("historical execution limits retain the actual failure category", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page.getByLabel("New chat recording").selectOption("full");
  await page.getByRole("textbox", { name: "Message" }).fill("loop fixture");
  await page.getByRole("textbox", { name: "Message" }).press("Enter");
  await expect(page.locator(".turn-error")).toContainText(
    "Execution limit reached",
  );
  const sid = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  await page.reload();
  await expect(page.locator(".turn-error")).toContainText(
    "Execution limit reached",
  );
  if (sid) await page.request.delete(`/api/sessions/${sid}`);
});

test("generic setup accepts pasted JSON and blocks invalid JSON", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page
    .getByRole("button", { name: "Interactive notebook", exact: true })
    .click();
  await page.getByLabel("Conversation mode").selectOption("work");
  await page.getByLabel("Setup input format").selectOption("json");
  await page.getByLabel("Setup JSON").fill("{");
  await page.getByRole("button", { name: "Review setup" }).click();
  await expect(page.getByRole("alert")).toContainText("Enter valid JSON");
  await expect(page.getByRole("textbox", { name: "Message" })).toBeDisabled();
  await page
    .getByLabel("Setup JSON")
    .fill(JSON.stringify({ subject: "JSON exercise", authorized: true }));
  await page.getByRole("button", { name: "Review setup" }).click();
  await expect(page.getByRole("textbox", { name: "Message" })).toBeEnabled();
});
