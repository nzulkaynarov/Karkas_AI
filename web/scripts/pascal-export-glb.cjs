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

/** Walls whose own geometry is missing from the exported file (not built yet when it ran). */
function wallsWithoutBody(file) {
  const glb = fs.readFileSync(file);
  const length = glb.readUInt32LE(12);
  const gltf = JSON.parse(glb.subarray(20, 20 + length).toString("utf8"));
  return (gltf.nodes || [])
    .filter((n) => n.extras && n.extras.kind === "wall" && n.mesh === undefined)
    .map((n) => n.extras.pascalId || n.name);
}

const ATTEMPTS = 4;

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
    // The export waits for the scene's models itself, but the editor builds walls over the
    // first frames: a busy scene can export before some walls have their geometry, and a
    // photo from it looks through them. Check the file and export again until every wall is in.
    let missing = [];
    for (let attempt = 1; attempt <= ATTEMPTS; attempt += 1) {
      await page.waitForTimeout(attempt === 1 ? 5_000 : 10_000);
      const [download] = await Promise.all([
        page.waitForEvent("download", { timeout: 300_000 }),
        button.click(),
      ]);
      await download.saveAs(out);
      missing = wallsWithoutBody(out);
      if (missing.length === 0) break;
    }
    if (missing.length > 0) {
      fs.rmSync(out, { force: true });
      // Shown to the person who asked for the photo, after «3D-модель не выгрузилась:».
      throw new Error(`редактор не достроил стены (${missing.length}) за ${ATTEMPTS} попытки. Повторите снимок.`);
    }
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(String(error && error.message ? error.message : error).split("\n")[0]);
  process.exit(1);
});
