import { test, expect } from "@playwright/test";
test("offline chat, complete tool cards, Markdown, context, cancellation, errors and isolation", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Notebook" })).toBeVisible();
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  const input = page.getByRole("textbox", { name: "Message" });
  await input.fill("two tools");
  await input.press("Enter");
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeVisible();
  const cards = page.locator(".tool-card");
  await expect(cards).toHaveCount(2);
  await expect(cards.first().locator(".tool-state")).toHaveText("Completed");
  await expect(cards.first()).not.toHaveAttribute("open");
  await cards.first().locator("summary").click();
  await expect(cards.first()).toHaveAttribute("open", "");
  await expect(cards.first()).toContainText('"sum": 5');
  await expect(page.locator(".markdown table")).toBeVisible();
  await expect(page.locator(".markdown pre")).toHaveText("print(6)");
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await expect(
    page.getByRole("complementary", { name: "Run details" }),
  ).toContainText("Tool completed");
  await expect(page.locator(".trace-overview")).toContainText("Unavailable");
  await page.getByRole("button", { name: "Close trace" }).click();
  await input.fill("remember");
  await input.press("Enter");
  await expect(page.locator(".markdown").last()).toContainText(
    "two tools | remember",
  );
  await page
    .locator(".message-actions")
    .first()
    .getByRole("button", { name: /model/ })
    .click();
  expect(
    await page
      .locator(".trace-panel dt")
      .filter({ hasText: "Model calls" })
      .evaluate((el) => el.nextElementSibling?.textContent),
  ).toBe("2");
  await page.getByRole("button", { name: "Close trace" }).click();
  await input.fill("slow");
  await input.press("Enter");
  const stop = page.getByRole("button", { name: "Stop generation" });
  await expect(stop).toBeEnabled();
  await stop.click();
  await expect(
    page.getByText("Run cancelled. No final response was added."),
  ).toBeVisible();
  await input.fill("fail");
  await input.press("Enter");
  await expect(page.locator(".turn-error")).toContainText("connection failed");
  await page.getByRole("button", { name: "New chat", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Notebook" })).toBeVisible();
  await expect(page.locator(".turn")).toHaveCount(0);
  await input.fill("remember");
  await input.press("Enter");
  await expect(page.locator(".markdown")).toHaveText("History: remember");
});

test("responsive themes, settings, safe Markdown and scroll behavior", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Notebook" })).toBeVisible();
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByLabel("Model identifier").fill("");
  await page.getByRole("button", { name: "Apply preferences" }).click();
  await expect(page.getByRole("alert")).toContainText("required");
  await page.getByLabel("Model identifier").fill("new-model");
  await page.getByRole("button", { name: "Apply preferences" }).click();
  await expect(page.locator(".model-indicator")).toContainText("new-model");
  const input = page.getByRole("textbox", { name: "Message" });
  await input.fill("<script>window.injected=true</script>");
  await input.press("Enter");
  await expect(page.locator(".markdown")).toBeVisible();
  expect(
    await page.evaluate(() => Reflect.get(window, "injected")),
  ).toBeUndefined();
  for (let i = 0; i < 6; i++) {
    await input.fill(`Message ${i}\n${"A long line. ".repeat(90)}`);
    await input.press("Enter");
    await expect(
      page.getByRole("button", { name: "Send message" }),
    ).toBeVisible();
  }
  await page.locator(".conversation-scroll").evaluate((el) => {
    el.scrollTop = 0;
    el.dispatchEvent(new Event("scroll"));
  });
  await expect(
    page.getByRole("button", { name: "Scroll to latest message" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Scroll to latest message" }).click();
  await expect(
    page.getByRole("button", { name: "Scroll to latest message" }),
  ).not.toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("textbox", { name: "Message" })).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await expect(
    page.getByRole("complementary", { name: "Run details" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Close trace" }).click();
});

test("mobile workspace drawer exposes registered agents and temporary conversations", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Notebook" })).toBeVisible();
  await page.getByRole("button", { name: "Open workspace sidebar" }).click();
  await expect(page.locator(".sidebar .brand-name")).toBeVisible();
  await expect(page.locator(".sidebar .agent-item")).toHaveText([
    "Notebook",
    "Plan notebook",
    "Interactive notebook",
    "Cache notebook",
  ]);
  await page.getByRole("button", { name: "New chat", exact: true }).click();
  await expect(page.locator(".sidebar-backdrop")).not.toBeVisible();
  await expect(page.getByRole("textbox", { name: "Message" })).toBeEnabled();
  await page.getByRole("textbox", { name: "Message" }).fill("hello");
  await page.getByRole("textbox", { name: "Message" }).press("Enter");
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Open workspace sidebar" }).click();
  await expect(page.locator(".conversation-item")).toContainText("hello");
  await page.getByRole("button", { name: "Close workspace sidebar" }).click();
});
