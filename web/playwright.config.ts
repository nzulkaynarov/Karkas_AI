import fs from "node:fs";
import { defineConfig, devices } from "@playwright/test";

const CANDIDATE_CHROMIUM = [
  "/home/umarbek/.cache/ms-playwright/chromium-1140/chrome-linux/chrome",
  "/home/umarbek/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome",
];
const executablePath = CANDIDATE_CHROMIUM.find((p) => fs.existsSync(p));

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 45_000,
  webServer: {
    command: "../scripts/start_desk.sh",
    url: "http://127.0.0.1:8090/api/health",
    reuseExistingServer: true,
    timeout: 20_000,
  },
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:8090",
    trace: "on-first-retry",
    screenshot: "only-on-failure",
    launchOptions: executablePath ? { executablePath } : undefined,
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
