import { test, expect } from "@playwright/test";

test("recorded invocation inspection, exact tool inputs, raw events and read-only refresh", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page.getByLabel("New chat recording").selectOption("full");
  await page
    .getByRole("textbox", { name: "Message", exact: true })
    .fill("two tools");
  await page
    .getByRole("textbox", { name: "Message", exact: true })
    .press("Enter");
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await page.getByRole("button", { name: "Expand run details" }).click();
  await expect(page.locator(".invocation-card")).toHaveCount(2);
  await page
    .locator(".invocation-card")
    .nth(1)
    .locator(":scope > summary")
    .click();
  await page
    .locator(".invocation-card")
    .nth(1)
    .getByText("Input", { exact: true })
    .click();
  await expect(page.locator(".inspection-message").last()).toContainText(
    "TOOL",
  );
  await expect(page.locator(".inspection-message").last()).toContainText(
    '"sum":6',
  );
  const count = await (
    await page.request.get("/verification/tool-count")
  ).json();
  await page.getByRole("button", { name: "Raw events" }).click();
  await expect(page.locator(".trace-timeline")).toContainText("Tool completed");
  const id = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  await page.reload();
  await expect(page.locator(".historical-label")).toBeVisible();
  await page.getByRole("button", { name: "Toggle run details" }).click();
  await expect(page.locator(".invocation-card")).toHaveCount(2);
  await expect
    .poll(
      async () =>
        await (await page.request.get("/verification/tool-count")).json(),
    )
    .toEqual(count);
  await page.request.delete(`/api/sessions/${id}`);
});
