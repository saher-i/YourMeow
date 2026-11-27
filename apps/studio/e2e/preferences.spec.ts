import { test, expect } from "@playwright/test";
const sourceSessions = new Set<string>();
test.afterEach(async ({ page, request }) => {
  const datasetId = await page
    .evaluate(() => localStorage.getItem("yourmeow-preference-dataset"))
    .catch(() => null);
  if (datasetId) await request.delete(`/api/preferences/datasets/${datasetId}`);
  for (const sessionId of sourceSessions)
    await request.delete(`/api/sessions/${sessionId}`);
  sourceSessions.clear();
});
async function dataset(page: import("@playwright/test").Page, name: string) {
  await page.getByRole("button", { name: "Preferences", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Preference Lab." }),
  ).toBeVisible();
  await page.getByRole("button", { name: "New dataset", exact: true }).click();
  await page.getByLabel("Dataset name", { exact: true }).fill(name);
  await page.getByLabel(/Synthetic verification dataset/).check();
  await page.getByRole("button", { name: "Save dataset", exact: true }).click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
}
async function settings(
  page: import("@playwright/test").Page,
  a: string,
  b: string,
) {
  await page.getByLabel("Candidate setup 1 model", { exact: true }).fill(a);
  await page.getByLabel("Candidate setup 2 model", { exact: true }).fill(b);
  await page.getByLabel(/Save this input context/).check();
  await page
    .getByRole("button", { name: "Generate candidates", exact: true })
    .click();
}

test("recorded invocation, blind tool proposals, human-label API, revisions, reload and native export", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page.getByLabel("New chat recording").selectOption("full");
  await page
    .getByRole("textbox", { name: "Message", exact: true })
    .fill("Use a tool");
  await page
    .getByRole("textbox", { name: "Message", exact: true })
    .press("Enter");
  await expect(
    page.getByRole("button", { name: "Send message", exact: true }),
  ).toBeVisible();
  const sid = await page.evaluate(() =>
    localStorage.getItem("yourmeow-session"),
  );
  if (sid) sourceSessions.add(sid);
  const before = (
    await (await page.request.get("/verification/tool-count")).json()
  ).count;
  await dataset(page, "Synthetic recorded preferences");
  await page
    .getByRole("button", { name: "Recorded invocation", exact: true })
    .click();
  await page.getByLabel("Source session", { exact: true }).selectOption(sid!);
  await expect(
    page.getByLabel("Source turn", { exact: true }).locator("option"),
  ).toHaveCount(2);
  const turnOptions = await page
    .getByLabel("Source turn", { exact: true })
    .locator("option")
    .all();
  await page
    .getByLabel("Source turn", { exact: true })
    .selectOption((await turnOptions[1].getAttribute("value"))!);
  const invOptions = page
    .getByLabel("Source model invocation", { exact: true })
    .locator("option");
  await expect(invOptions).toHaveCount(3);
  await page
    .getByLabel("Source model invocation", { exact: true })
    .selectOption((await invOptions.nth(2).getAttribute("value"))!);
  await page
    .locator(".preference-context details")
    .first()
    .locator("summary")
    .click();
  await expect(page.locator(".context-messages")).toContainText("tool");
  await page.screenshot({
    path: "../../docs/screenshots/preferences-recorded-context.png",
    fullPage: true,
  });
  await settings(page, "preference-proposal", "preference-clarifier");
  await expect(
    page.getByRole("button", { name: "Save preference", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".preference-candidate")).toHaveCount(2);
  await expect(page.locator(".proposed-tool")).toContainText("Not executed");
  await expect(page.locator(".candidate-provenance")).toHaveCount(0);
  await expect(page.locator(".candidate-columns")).not.toContainText(
    "fixture-proposer",
  );
  const after = (
    await (await page.request.get("/verification/tool-count")).json()
  ).count;
  expect(after).toBe(before);
  await page.locator(".proposed-tool summary").click();
  await expect(page.locator(".proposed-tool")).toContainText('"a": 2');
  const chosen = page
    .locator(".preference-candidate")
    .filter({ hasText: "Which numbers should I add?" });
  await chosen.getByRole("button", { name: /Choose/ }).click();
  await page
    .getByLabel("Preference reason", { exact: true })
    .fill("Synthetic verification selection: asks for explicit numbers.");
  await page.locator(".candidate-columns").scrollIntoViewIfNeeded();
  await page.screenshot({
    path: "../../docs/screenshots/preferences-blind-comparison.png",
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Save preference", exact: true })
    .click();
  await expect(
    page.getByText("Preference saved · revision 1.", { exact: true }),
  ).toBeVisible();
  const cid = await page.evaluate(() =>
    localStorage.getItem("yourmeow-preference-comparison"),
  );
  const saved = await (
    await page.request.get(`/api/preferences/comparisons/${cid}`)
  ).json();
  expect(saved.label.synthetic).toBe(true);
  expect(saved.label.label_source).toBe("human");
  expect(
    saved.candidates.find(
      (c: { id: string }) => c.id === saved.label.chosen_candidate_id,
    ).response.content,
  ).toContain("Which numbers");
  await page.reload();
  await expect(page.locator(".preference-candidate")).toHaveCount(2);
  expect(
    await page.evaluate(() =>
      localStorage.getItem("yourmeow-preference-comparison"),
    ),
  ).toBe(cid);
  await page.locator(".candidate-provenance summary").click();
  await expect(page.locator(".candidate-provenance")).toContainText(
    "fixture-proposer",
  );
  await page.screenshot({
    path: "../../docs/screenshots/preferences-saved-provenance.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Tie", exact: true }).click();
  await page
    .getByRole("button", { name: "Save preference", exact: true })
    .click();
  await expect(
    page.getByText("Preference saved · revision 2.", { exact: true }),
  ).toBeVisible();
  await page
    .locator(".preference-candidate")
    .filter({ hasText: "Which numbers should I add?" })
    .getByRole("button", { name: /Choose/ })
    .click();
  await page
    .getByRole("button", { name: "Save preference", exact: true })
    .click();
  await expect(
    page.getByText("Preference saved · revision 3.", { exact: true }),
  ).toBeVisible();
  await page.getByLabel(/Include synthetic records for verification/).check();
  await page
    .getByRole("button", { name: "Prepare export", exact: true })
    .click();
  await expect(page.locator(".export-summary")).toContainText(
    "1 strict preferences exported",
  );
  const download = page.getByRole("link", {
    name: "Download JSONL",
    exact: true,
  });
  expect(
    await (
      await page.request.get((await download.getAttribute("href"))!)
    ).text(),
  ).toContain('"tool_calls"');
  await page
    .getByLabel("Preference export format", { exact: true })
    .selectOption("dpo");
  await page
    .getByRole("button", { name: "Prepare export", exact: true })
    .click();
  await expect(page.locator(".export-summary")).toContainText(
    "tool context not supported",
  );
  await page
    .getByRole("button", { name: "Switch to dark theme", exact: true })
    .click();
  await page.locator(".candidate-columns").scrollIntoViewIfNeeded();
  await page.screenshot({
    path: "../../docs/screenshots/preferences-dark.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator(".preference-candidate").first()).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: "../../docs/screenshots/preferences-mobile.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 1280, height: 900 });
  page.once("dialog", (d) => d.accept());
  await page
    .getByRole("button", { name: "Delete dataset", exact: true })
    .click();
  await expect(
    page
      .locator(".dataset-row")
      .filter({ hasText: "Synthetic recorded preferences" }),
  ).toHaveCount(0);
});

test("custom text DPO, failed candidate revision and cancellation", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await dataset(page, "Synthetic text preferences");
  await page
    .getByLabel("Comparison prompt", { exact: true })
    .fill("Which numbers should be added?");
  await page.getByLabel(/Offer this agent/).uncheck();
  await settings(page, "preference-text", "preference-clarifier");
  await expect(
    page.getByRole("button", { name: "Save preference", exact: true }),
  ).toBeVisible();
  await page
    .locator(".preference-candidate")
    .filter({ hasText: "Which numbers should I add?" })
    .getByRole("button", { name: /Choose/ })
    .click();
  await page
    .getByRole("button", { name: "Save preference", exact: true })
    .click();
  await expect(
    page.getByText("Preference saved · revision 1.", { exact: true }),
  ).toBeVisible();
  await page.getByLabel(/Include synthetic records for verification/).check();
  await page
    .getByLabel("Preference export format", { exact: true })
    .selectOption("dpo");
  await page
    .getByRole("button", { name: "Prepare export", exact: true })
    .click();
  await expect(page.locator(".export-summary")).toContainText(
    "1 strict preferences exported",
  );
  const link = await page
    .getByRole("link", { name: "Download JSONL", exact: true })
    .getAttribute("href");
  const row = JSON.parse((await (await page.request.get(link!)).text()).trim());
  expect(row.chosen[0].content).toBe("Which numbers should I add?");
  expect(row.prompt.at(-1).content).toBe("Which numbers should be added?");
  await page
    .getByRole("button", { name: "New comparison", exact: true })
    .click();
  await settings(page, "preference-retry", "preference-clarifier");
  await expect(
    page.getByRole("button", { name: "Regenerate candidate", exact: true }),
  ).toBeVisible();
  const oldId = await page.evaluate(() =>
    localStorage.getItem("yourmeow-preference-comparison"),
  );
  await page
    .getByRole("button", { name: "Regenerate candidate", exact: true })
    .click();
  await expect(page.locator(".preference-candidate")).toContainText([
    "completed",
    "completed",
  ]);
  const newId = await page.evaluate(() =>
    localStorage.getItem("yourmeow-preference-comparison"),
  );
  expect(newId).not.toBe(oldId);
  const original = await (
    await page.request.get(`/api/preferences/comparisons/${oldId}`)
  ).json();
  expect(
    original.candidates.some((c: { status: string }) => c.status === "failed"),
  ).toBe(true);
  await page
    .getByRole("button", { name: "New comparison", exact: true })
    .click();
  await settings(page, "preference-wait", "preference-clarifier");
  await expect(
    page.getByRole("button", { name: "Cancel generation", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Cancel generation", exact: true })
    .click();
  await expect(
    page.getByText(
      "Generation cancelled. Completed candidates were preserved.",
      { exact: true },
    ),
  ).toBeVisible();
  await page.getByRole("button", { name: "Skip", exact: true }).click();
  await page
    .getByRole("button", { name: "Save preference", exact: true })
    .click();
  await expect(
    page.getByText("Preference saved · revision 1.", { exact: true }),
  ).toBeVisible();
  page.once("dialog", (d) => d.accept());
  await page
    .getByRole("button", { name: "Delete dataset", exact: true })
    .click();
});
