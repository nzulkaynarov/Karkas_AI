import { createHash, X509Certificate } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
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

/**
 * Over https the test browser trusts the server's own certificate the way people's devices do
 * once its CA is installed (pinned by its key). Ignoring certificate errors instead makes
 * Chromium drop some CORS-mode requests (ERR_TOO_MANY_RETRIES on the stylesheet).
 */
function trustServerCertificate(): string[] {
  const dir = process.env.KARKAS_TLS_DIR || path.join(os.homedir(), ".local/share/karkas-desk/tls");
  const cert = path.join(dir, "server.crt");
  if (!fs.existsSync(cert)) return [];
  const spki = new X509Certificate(fs.readFileSync(cert)).publicKey.export({ type: "spki", format: "der" });
  return [`--ignore-certificate-errors-spki-list=${createHash("sha256").update(spki).digest("base64")}`];
}
const launchArgs = (process.env.PLAYWRIGHT_BASE_URL ?? "").startsWith("https:") ? trustServerCertificate() : [];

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
    // PLAYWRIGHT_BASE_URL=https://<LAN IP>:8443 walks the suite as people reach it: over the
    // network, with the server's own certificate.
    baseURL: process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:8090",
    // (the browser trusts the pinned key above; this covers the API calls made from Node)
    ignoreHTTPSErrors: launchArgs.length > 0,
    trace: "on-first-retry",
    screenshot: "only-on-failure",
    launchOptions: { ...(executablePath ? { executablePath } : {}), args: launchArgs },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
