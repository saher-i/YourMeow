import { test, expect } from "@playwright/test";
import path from "node:path";
test("LM Studio tools and multi-turn context through the actual interface", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "NegoCat" })).toBeVisible();
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  const screenshots = path.resolve("../../docs/screenshots");
  await page.screenshot({
    animations: "disabled",
    path: path.join(screenshots, "studio-light.png"),
  });
  const input = page.getByRole("textbox", { name: "Message" });
  async function ask(text: string) {
    await input.fill(text);
    await input.press("Enter");
    await expect(
      page.getByRole("button", { name: "Send message" }),
    ).toBeVisible({ timeout: 90000 });
    await expect(page.locator(".turn-error").last()).not.toBeVisible();
  }
  await ask(
    "Use calculate_savings with current_bill=90 and target_bill=65, then explain the result.",
  );
  await expect(page.locator(".tool-card").first()).toContainText("Completed");
  await page.locator(".tool-card").first().locator("summary").click();
  await expect(page.locator(".tool-card").first()).toContainText(
    '"monthly_savings": 25',
  );
  await expect(page.locator(".markdown").last()).toContainText("300");
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await expect(page.locator(".trace-panel")).toContainText("Tool completed");
  await page.screenshot({
    animations: "disabled",
    path: path.join(screenshots, "studio-tools-trace.png"),
  });
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await page.screenshot({
    animations: "disabled",
    path: path.join(screenshots, "studio-dark.png"),
  });
  await page.getByRole("button", { name: "Close trace" }).click();
  await ask(
    "What was the target monthly bill in my previous question? Answer briefly without using tools.",
  );
  await expect(page.locator(".markdown").last()).toContainText("65");
  await ask(
    'Use compare_offers for current_bill=90 and offers=[{"name":"Offer A","monthly_bill":65},{"name":"Offer B","monthly_bill":75}], then summarize the actual results.',
  );
  await expect(page.locator(".tool-card").last()).toContainText("Completed");
  const comparison = page.locator(".turn").last().locator(".tool-card");
  await expect(comparison.locator(".tool-name")).toHaveText("compare_offers");
  await comparison.locator("summary").click();
  await expect(comparison).toContainText('"first_year_savings": 180');
  await expect(page.locator(".markdown").last()).toContainText("180");
  await ask(
    'Use validate_offer for offer={"name":"Offer C","monthly_bill":75}, max_monthly_bill=70. No contract constraint is specified. Explain the result.',
  );
  await expect(page.locator(".tool-card").last()).toContainText("Completed");
  await expect(page.locator(".turn").last().locator(".tool-name")).toHaveText(
    "validate_offer",
  );
  await page.locator(".tool-card").last().locator("summary").click();
  await expect(page.locator(".tool-card").last()).toContainText(
    "monthly_bill_exceeds_budget",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator(".conversation-scroll").evaluate((el) => {
    el.scrollTop = el.scrollHeight;
  });
  await page.screenshot({
    animations: "disabled",
    path: path.join(screenshots, "studio-mobile.png"),
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await page.getByRole("button", { name: "New chat", exact: true }).click();
  await expect(page.getByRole("heading", { name: "NegoCat" })).toBeVisible();
  await expect(page.locator(".turn")).toHaveCount(0);
  await input.fill(
    "Write an extensive 200-item numbered list of general budgeting ideas.",
  );
  await input.press("Enter");
  await expect(
    page.getByRole("button", { name: "Stop generation" }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "Stop generation" }).click();
  await expect(
    page.getByText("Run interrupted. No final response was added."),
  ).toBeVisible();
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
});

test("unreachable model endpoint produces an actionable error", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "NegoCat" })).toBeVisible();
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page
    .getByRole("textbox", { name: "Base URL optional", exact: true })
    .fill("http://127.0.0.1:1/v1");
  await page.getByRole("button", { name: "Apply preferences" }).click();
  await page.getByRole("textbox", { name: "Message" }).fill("Hello");
  await page.getByRole("textbox", { name: "Message" }).press("Enter");
  await expect(page.locator(".turn-error")).toContainText(
    /unavailable|timed out|failed|Cannot verify the requested inference mode/i,
    { timeout: 90000 },
  );
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeVisible();
  await expect(page.locator(".markdown")).toHaveCount(0);
});

test("inference thinking setting and persisted metrics", async ({ page }) => {
  test.skip(
    process.env.STUDIO_INFERENCE !== "1",
    "Explicit local profiling verification only",
  );
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page.getByLabel("New chat recording").selectOption("full");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const thinking = page.getByRole("combobox", { name: "Thinking mode" });
  await expect(thinking).toBeVisible();
  await thinking.selectOption("off");
  await page.screenshot({
    path: "../../docs/screenshots/m46-thinking-settings.png",
  });
  await page.getByRole("button", { name: "Apply preferences" }).click();
  const input = page.getByRole("textbox", { name: "Message", exact: true });
  await input.fill(
    "Use calculate_savings with current_bill=90 and target_bill=65, then explain the actual result briefly.",
  );
  await input.press("Enter");
  await expect(page.getByRole("button", { name: "Send message" })).toBeVisible({
    timeout: 90000,
  });
  await expect(page.locator(".tool-card").first()).toContainText("Completed");
  const id = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  const saved = await (
    await page.request.get(`/api/sessions/${id}/export`)
  ).json();
  const run = saved.runs[0];
  expect(run.run.model_config_snapshot.inference.thinking).toBe("off");
  expect(run.model_invocations.length).toBeGreaterThanOrEqual(2);
  expect(
    run.model_invocations[0].inference_metrics.values.reasoning_tokens.value,
  ).toBe(0);
  expect(
    run.model_invocations[1].messages.some(
      (m: { role: string; content: string }) =>
        m.role === "tool" && m.content.includes('"monthly_savings":25'),
    ),
  ).toBe(true);
  await page.getByRole("button", { name: "Toggle run details" }).click();
  const card = page.locator(".invocation-card").first();
  await card.locator(":scope > summary").click();
  await card.getByText("Inference Metrics", { exact: true }).click();
  await expect(card).toContainText("reasoning_tokens_zero");
  await page.screenshot({
    path: "../../docs/screenshots/m46-inference-metrics.png",
  });
  await page.reload();
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(
    page.getByRole("combobox", { name: "Thinking mode" }),
  ).toHaveValue("off");
  await page.request.delete(`/api/sessions/${id}`);
});

test("Qwen-only registered settings preserve thinking overrides", async ({
  page,
}) => {
  test.skip(
    process.env.STUDIO_QWEN_ONLY !== "1",
    "Explicit consumer availability verification",
  );
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  const registration = await (
    await page.request.get("/api/agents/negocat")
  ).json();
  expect(registration.allowed_models).toEqual([
    ["lmstudio", "qwen/qwen3.5-9b"],
  ]);
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(page.getByLabel("Provider", { exact: true })).toBeDisabled();
  await expect(
    page.getByLabel("Model identifier", { exact: true }),
  ).toHaveValue("qwen/qwen3.5-9b");
  await expect(
    page.getByLabel("Model identifier", { exact: true }),
  ).toBeDisabled();
  const thinking = page.getByRole("combobox", { name: "Thinking mode" });
  await expect(thinking).toHaveValue("off");
  await thinking.selectOption("on");
  await expect(thinking).toHaveValue("on");
  await page.screenshot({
    path: "../../docs/screenshots/m461-qwen-only-settings.png",
  });
  await thinking.selectOption("off");
  await page.getByRole("button", { name: "Apply preferences" }).click();
  // No inference is requested; the balanced benchmark remains uncontended.
});
