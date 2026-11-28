import { test, expect } from "@playwright/test";
test("reasoning router decisions, optional plans, fallback, cancellation and history", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page
    .locator(".agent-item")
    .filter({ hasText: "Plan notebook" })
    .click();
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const toggle = page.getByLabel("Enable Reasoning Router");
  await expect(toggle).not.toBeChecked();
  await toggle.check();
  await page.getByLabel("Enable PlanCat").uncheck();
  await expect(page.getByLabel("Router model", { exact: true })).toHaveValue(
    "fixture-router",
  );
  await page.getByRole("button", { name: "Apply preferences" }).click();
  await page.getByLabel("New chat recording").selectOption("full");
  const input = page.getByRole("textbox", { name: "Message", exact: true });
  async function ask(text: string) {
    await input.fill(text);
    await input.press("Enter");
    await expect(
      page.getByRole("button", { name: "Send message" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Toggle run details" }).click();
  }
  await ask("hello");
  await expect(page.locator(".planner-card")).toContainText(
    "PlanCat · disabled",
  );
  await page.locator(".router-card > summary").click();
  await expect(page.locator(".router-card")).toContainText("No");
  const id = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  let session = await (await page.request.get(`/api/sessions/${id}`)).json();
  expect(session.runs[0].run.planning.planner_invoked).toBe(false);
  await page.getByRole("button", { name: "Close trace" }).click();
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByLabel("Enable PlanCat").check();
  await page.getByRole("button", { name: "Apply preferences" }).click();
  await ask("two tools");
  await expect(page.locator(".planner-card")).toContainText(
    "PlanCat · completed",
  );
  session = await (await page.request.get(`/api/sessions/${id}`)).json();
  expect(session.runs[1].run.planning.planner_invoked).toBe(true);
  expect(
    session.runs[1].events.filter(
      (e: { type: string }) => e.type === "router_started",
    ),
  ).toHaveLength(1);
  expect(session.runs[1].run.tool_calls).toBe(2);
  await page.getByRole("button", { name: "Close trace" }).click();
  await ask("fail route");
  await page.locator(".router-card > summary").click();
  await expect(page.locator(".router-card")).toContainText(
    "Router fallback to thinking ON: RuntimeError",
  );
  await expect(page.locator(".planner-card")).toContainText(
    "PlanCat · completed",
  );
  await page.reload();
  await expect(page.locator(".historical-label").first()).toBeVisible();
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await expect(page.locator(".router-card")).toContainText("fallback");
  await page.getByRole("button", { name: "Close trace" }).click();
  // Settings intentionally default to registration on refresh; re-enable routing.
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByLabel("Enable Reasoning Router").check();
  await page.getByRole("button", { name: "Apply preferences" }).click();
  await input.fill("slow route");
  await input.press("Enter");
  await expect(
    page.getByRole("button", { name: "Stop generation" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await expect(page.locator(".router-card")).toContainText("running");
  await page.getByRole("button", { name: "Stop generation" }).click();
  await expect(page.locator(".trace-overview")).toContainText("Cancelled");
  session = await (await page.request.get(`/api/sessions/${id}`)).json();
  const last = session.runs.at(-1).run;
  expect(last.model_calls).toBe(0);
  expect(last.planning.planner_invoked).toBe(false);
  await page.request.delete(`/api/sessions/${id}`);
});
