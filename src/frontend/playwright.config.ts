/**
 * Playwright: browser end-to-end tests in e2e/*.spec.ts, run in real Chromium against the whole application.
 * Start everything with `make test-e2e` (tests/e2e/run_e2e.py), which builds and serves the app and its backends and
 * passes the app's address in E2E_BASE_URL. The specs never mock anything inside the app.
 */
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  testMatch: "**/*.spec.ts",
  // One worker: the tests share one database and one ML API; each test still signs up its own user.
  workers: 1,
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  // No retries: a flaky test must fail loudly and be fixed, not be hidden by a rerun (lecture: never just rerun).
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { outputFolder: "e2e-report", open: "never" }]],
  outputDir: "e2e-results",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://127.0.0.1:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
