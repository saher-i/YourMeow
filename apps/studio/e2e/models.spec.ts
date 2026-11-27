import { test, expect } from "@playwright/test";

test("discovered and custom model settings preserve a saved conversation across switching and refresh", async ({
  page,
}) => {
  const first = "liquid/lfm2.5-1.2b",
    second = "qwen/qwen3.5-9b";
  await page.route("**/api/agents/notebook/models", (route) =>
    route.fulfill({ json: { models: [first, second] } }),
  );
  await page.route("**/api/agents/notebook/inference-capabilities", (route) =>
    route.fulfill({ json: { thinking_modes: [], source: "offline fixture" } }),
  );
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page.getByLabel("New chat recording").selectOption("full");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByLabel("Provider", { exact: true }).fill("lmstudio");
  await page
    .getByRole("combobox", { name: "Available LM Studio models" })
    .selectOption(first);
  await page.getByRole("button", { name: "Apply preferences" }).click();
  const input = page.getByRole("textbox", { name: "Message", exact: true });
  await input.fill("My original context.");
  await input.press("Enter");
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeVisible();
  const id = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page
    .getByRole("combobox", { name: "Available LM Studio models" })
    .selectOption(second);
  await page.getByRole("button", { name: "Apply preferences" }).click();
  await expect(page.locator(".conversation-heading")).toContainText(second);
  await input.fill("remember");
  await input.press("Enter");
  await expect(page.locator(".markdown").last()).toContainText(
    "My original context. | remember",
  );
  const saved = await (
    await page.request.get(`/api/sessions/${id}/export`)
  ).json();
  expect(
    saved.runs.map(
      (r: { run: { model_config_snapshot: { name: string } } }) =>
        r.run.model_config_snapshot.name,
    ),
  ).toEqual([first, second]);
  expect(
    saved.runs[1].model_invocations[0].messages
      .filter((m: { role: string }) => m.role === "user")
      .map((m: { content: string }) => m.content),
  ).toEqual(["My original context.", "remember"]);
  await page.reload();
  await expect(page.locator(".conversation-heading")).toContainText(second);
  await input.fill("remember");
  await input.press("Enter");
  await expect(page.locator(".markdown").last()).toContainText(
    "My original context. | remember | remember",
  );
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page
    .getByRole("textbox", { name: "Model identifier", exact: true })
    .fill("custom-checkpoint");
  await page.getByRole("button", { name: "Apply preferences" }).click();
  await expect(page.locator(".conversation-heading")).toContainText(
    "custom-checkpoint",
  );
  await page.request.delete(`/api/sessions/${id}`);
});
