import { defineConfig } from "@playwright/test";
const live = process.env.STUDIO_LIVE === "1";
export default defineConfig({
  testDir: "./e2e",
  testIgnore: live
    ? [
        "**/offline.spec.ts",
        "**/sessions.spec.ts",
        "**/preferences.spec.ts",
        "**/invocations.spec.ts",
        "**/models.spec.ts",
      ]
    : "**/live.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 120000,
  use: {
    baseURL: live
      ? process.env.STUDIO_LIVE_URL || "http://127.0.0.1:8000"
      : "http://127.0.0.1:8001",
    channel: process.env.STUDIO_BROWSER === "chromium" ? undefined : "chrome",
    headless: true,
    screenshot: "only-on-failure",
  },
  webServer: live
    ? undefined
    : {
        command: ".venv/bin/python -m tests.fixtures.studio_host",
        cwd: "../..",
        url: "http://127.0.0.1:8001/api/health",
        reuseExistingServer: false,
        timeout: 30000,
      },
});
