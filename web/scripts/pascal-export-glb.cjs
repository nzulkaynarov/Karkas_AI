/**
 * Export a Pascal project to GLB with the stock editor's own "Export GLB" (Settings → Export),
 * in headless Chromium on this server. Used by the portal's photo job
 * (karkas_ai.services.pascal_scene.export_glb).
 *
 *   node web/scripts/pascal-export-glb.cjs <editor-origin> <project-id> <out.glb>
 *
 * The editor is the unmodified runtime on loopback (karkas-pascal.service, PASCAL_AUTH=proxy).
 * Chromium: PLAYWRIGHT_CHROMIUM, else the newest one Playwright has installed.
 */
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("@playwright/test");

function chromiumPath() {
  if (process.env.PLAYWRIGHT_CHROMIUM) return process.env.PLAYWRIGHT_CHROMIUM;
  const root = path.join(require("node:os").homedir(), ".cache", "ms-playwright");
  const found = fs.existsSync(root)
    ? fs
        .readdirSync(root)
        .filter((d) => d.startsWith("chromium-"))
        .sort((a, b) => Number(b.split("-")[1]) - Number(a.split("-")[1]))
        .flatMap((d) => ["chrome-linux64/chrome", "chrome-linux/chrome"].map((p) => path.join(root, d, p)))
        .find((p) => fs.existsSync(p))
    : undefined;
  return found;
}

(async () => {
  const [origin, project, out] = process.argv.slice(2);
  if (!origin || !project || !out) throw new Error("usage: <editor-origin> <project-id> <out.glb>");
  const executablePath = chromiumPath();
  const browser = await chromium.launch({
    ...(executablePath ? { executablePath } : {}),
    // software WebGL: the server has no display
    args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
    await page.goto(`${origin}/project/${encodeURIComponent(project)}`);
    await page.getByText("Settings", { exact: true }).first().click({ timeout: 120_000 });
    const button = page.getByRole("button", { name: "Export GLB" });
    await button.waitFor({ timeout: 120_000 });
    // the export waits for the scene's models itself; give the first frames a moment
    await page.waitForTimeout(5_000);
    const [download] = await Promise.all([
      page.waitForEvent("download", { timeout: 300_000 }),
      button.click(),
    ]);
    await download.saveAs(out);
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(String(error && error.message ? error.message : error).split("\n")[0]);
  process.exit(1);
});
