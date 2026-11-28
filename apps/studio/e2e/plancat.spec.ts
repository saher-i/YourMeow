import { test, expect } from "@playwright/test";
import fs from "node:fs/promises";
import path from "node:path";
const live = process.env.STUDIO_LIVE === "1";
test("PlanCat settings, upfront trace and read-only historical restoration", async ({
  page,
}) => {
  test.setTimeout(330000);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  if (!live)
    await page
      .locator(".agent-item")
      .filter({ hasText: "Plan notebook" })
      .click();
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  if (live) {
    await expect(page.getByLabel("Enable PlanCat")).not.toBeChecked();
    await page.getByLabel("Enable PlanCat").check();
  } else await expect(page.getByLabel("Enable PlanCat")).toBeChecked();
  await expect(page.getByLabel("Executor reasoning")).toHaveValue("adaptive");
  await expect(page.getByLabel("Planner model")).toHaveValue(
    live ? "qwen/qwen3.5-9b" : "fixture-planner",
  );
  const shots = path.resolve("../../docs/screenshots");
  const prefix = `m48-${live ? "live" : "offline"}`;
  await page.screenshot({ path: path.join(shots, `${prefix}-settings.png`) });
  for (const enabled of [true, false]) {
    await page.getByLabel("Enable PlanCat").setChecked(enabled);
    for (const mode of ["on", "off"]) {
      await page.getByLabel("Executor reasoning").selectOption(mode);
      await expect(page.getByLabel("Executor reasoning")).toHaveValue(mode);
    }
    if (!enabled && !live)
      await expect(page.getByRole("option", { name: /Adaptive/ })).toHaveCount(
        0,
      );
  }
  await page.getByLabel("Enable PlanCat").setChecked(true);
  await page.getByLabel("Executor reasoning").selectOption("adaptive");
  await page.getByRole("button", { name: "Apply preferences" }).click();
  await page.getByLabel("New chat recording").selectOption("full");
  const input = page.getByRole("textbox", { name: "Message", exact: true });
  async function ask(text: string) {
    await input.fill(text);
    await input.press("Enter");
    await expect(
      page.getByRole("button", { name: "Send message" }),
    ).toBeVisible({ timeout: 180000 });
  }
  await ask("Hello.");
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await expect(page.locator(".planner-card")).toBeVisible();
  await page.locator(".planner-card > summary").click();
  await expect(page.locator(".planner-card")).toContainText(
    "Applied executor thinking",
  );
  await page.screenshot({ path: path.join(shots, `${prefix}-trace.png`) });
  if (live) {
    await page.getByRole("button", { name: "Close trace" }).click();
    await ask(
      "Use calculate_savings with current_bill=90 and target_bill=65. Explain the actual result.",
    );
    await page.getByRole("button", { name: "Toggle run details" }).click();
    await page.locator(".planner-card > summary").click();
    await page.screenshot({
      path: path.join(shots, "m48-live-tool-trace.png"),
    });
  }
  const sessionId = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  const session = await (
    await page.request.get(`/api/sessions/${sessionId}`)
  ).json();
  const runs = [];
  for (const item of session.runs)
    runs.push(
      await (await page.request.get(`/api/runs/${item.run.id}`)).json(),
    );
  if (live) {
    const out = path.resolve("../../docs/examples/plancat");
    await fs.mkdir(out, { recursive: true });
    await fs.writeFile(
      path.join(out, "live-smoke.json"),
      JSON.stringify({ synthetic_verification: true, session, runs }, null, 2) +
        "\n",
    );
  }
  await page.reload();
  await expect(page.locator(".historical-label").first()).toBeVisible();
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await expect(page.locator(".planner-card")).toBeVisible();
  await page.locator(".planner-card > summary").click();
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await page.screenshot({
    path: path.join(shots, `${prefix}-historical-dark.png`),
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: path.join(shots, `${prefix}-mobile.png`) });
  const restored = await (
    await page.request.get(`/api/sessions/${sessionId}`)
  ).json();
  expect(restored.runs.map((r: { run: { id: string } }) => r.run.id)).toEqual(
    session.runs.map((r: { run: { id: string } }) => r.run.id),
  );
  if (!live) await page.request.delete(`/api/sessions/${sessionId}`);
});
