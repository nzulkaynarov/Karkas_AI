import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, devices } from "@playwright/test";

const CANDIDATE_CHROMIUM = [
  "/home/umarbek/.cache/ms-playwright/chromium-1140/chrome-linux/chrome",
  "/home/umarbek/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome",
];
const executablePath = CANDIDATE_CHROMIUM.find((p) => fs.existsSync(p));

/**
 * E2E logs in with a foreman token (read + field actions, no ГИП rights). Taken from
 * KARKAS_E2E_TOKEN, else from the `foreman:` entry of KARKAS_AUTH_TOKENS in ../.env.
 */
function resolveE2eToken(): string {
  if (process.env.KARKAS_E2E_TOKEN) return process.env.KARKAS_E2E_TOKEN;
  const configDir = path.dirname(fileURLToPath(import.meta.url));
  const envPath = path.resolve(configDir, "../.env");
  if (!fs.existsSync(envPath)) return "";
  const line = fs
    .readFileSync(envPath, "utf-8")
    .split("\n")
    .find((l) => l.startsWith("KARKAS_AUTH_TOKENS="));
  const raw = (line ?? "").slice("KARKAS_AUTH_TOKENS=".length).replace(/^"|"$/g, "");
  const entry = raw.split(";").find((e) => e.trim().startsWith("foreman:"));
  return entry ? entry.slice(entry.lastIndexOf(":") + 1).trim() : "";
}
process.env.KARKAS_E2E_TOKEN = resolveE2eToken();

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
