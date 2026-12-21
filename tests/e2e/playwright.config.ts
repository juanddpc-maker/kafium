import { defineConfig, devices } from "@playwright/test";

// Expects Kafium to be running locally (scripts/start-local.ps1).
// scripts/test.ps1 starts the API and web automatically when needed.
export default defineConfig({
  testDir: "./tests",
  timeout: 30_000,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.WEB_URL ?? "http://localhost:3000",
    locale: "es-MX",
    trace: "retain-on-failure",
  },
  // PLAYWRIGHT_CHANNEL=chrome uses an installed Google Chrome instead of the bundled Chromium.
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], channel: process.env.PLAYWRIGHT_CHANNEL || undefined },
    },
  ],
});
