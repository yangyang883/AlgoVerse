import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests/e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: "http://127.0.0.1:5178",
    viewport: { width: 1440, height: 1100 },
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    launchOptions: process.env.BROWSER_PATH
      ? { executablePath: process.env.BROWSER_PATH }
      : {},
  },
  webServer: [
    {
      command: `"${process.env.E2E_PYTHON || "python"}" -m uvicorn app.main:app --host 127.0.0.1 --port 8011`,
      cwd: "../backend",
      url: "http://127.0.0.1:8011/api/v1/health",
      timeout: 120_000,
      reuseExistingServer: Boolean(process.env.E2E_REUSE),
      env: { ALGOVERSE_DB_PATH: ".runtime/frontend-e2e.sqlite" },
    },
    {
      command: "npm run dev -- --port 5178 --strictPort",
      url: "http://127.0.0.1:5178",
      timeout: 60_000,
      reuseExistingServer: Boolean(process.env.E2E_REUSE),
      env: { VITE_API_TARGET: "http://127.0.0.1:8011" },
    },
  ],
});
