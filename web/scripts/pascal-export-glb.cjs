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

/** What must be seen in a photo, as people call it. The roof's segments are merged into it. */
const PARTS = {
  wall: "стены",
  window: "окна",
  door: "двери",
  slab: "полы",
  ceiling: "потолки",
  roof: "крыша",
  item: "мебель и свет",
  "imported-mesh": "участок и свои модели",
};

/** The project's visible parts: [id, type]. */
async function projectParts(origin, project) {
  const reply = await fetch(`${origin}/api/scenes/${encodeURIComponent(project)}`);
  if (!reply.ok) throw new Error(`проект не читается (${reply.status})`);
  const data = await reply.json();
  const nodes = (data.graph || data).nodes;
  const shown = (node) => !node || (node.visible !== false && shown(nodes[node.parentId]));
  return Object.values(nodes)
    .filter((n) => PARTS[n.type] && shown(n))
    .map((n) => [n.id, n.type]);
}

/** The file's own description of itself (the JSON chunk of a GLB). */
function readGltf(file) {
  const glb = fs.readFileSync(file);
  return JSON.parse(glb.subarray(20, 20 + glb.readUInt32LE(12)).toString("utf8"));
}

/** The project's parts the file lacks: not there, or there without geometry (not built yet
 * when the export ran). A wall needs its own body: its openings alone do not count. */
function missingParts(gltf, parts) {
  const nodes = gltf.nodes || [];
  const byId = new Map(nodes.map((n) => [n.extras && n.extras.pascalId, n]));
  const solid = (n) => n.mesh !== undefined || (n.children || []).some((i) => solid(nodes[i]));
  return parts.filter(([id, type]) => {
    const node = byId.get(id);
    return !node || (type === "wall" ? node.mesh === undefined : !solid(node));
  });
}

/** House surfaces left with neither a colour nor a texture: their finish has not loaded yet,
 * and they would come out plain white. (Furniture may be white on purpose, a finish is not.) */
function bareSurfaces(gltf) {
  const nodes = gltf.nodes || [];
  const bare = (i) => {
    const paint = ((gltf.materials || [])[i] || {}).pbrMetallicRoughness || {};
    return i !== undefined && !paint.baseColorTexture && !paint.baseColorFactor;
  };
  const used = (n) =>
    n.mesh === undefined ? [] : gltf.meshes[n.mesh].primitives.map((part) => part.material);
  const own = (n) => [n, ...(n.children || []).map((i) => nodes[i]).filter((c) => !(c.extras && c.extras.pascalId))];
  return nodes
    .filter((n) => n.extras && ["wall", "slab", "ceiling"].includes(n.extras.kind))
    .filter((n) => own(n).flatMap(used).some(bare))
    .map((n) => [n.extras.pascalId, n.extras.kind]);
}

/** Pictures and models still on their way to the page. */
function watchLoading(page) {
  const asset = (r) => r.resourceType() === "image" || /\.(glb|gltf|bin|ktx2|webp|png|jpe?g|hdr|exr)(\?|$)/i.test(r.url());
  const coming = new Set();
  let changed = Date.now();
  const done = (r) => {
    if (coming.delete(r)) changed = Date.now();
  };
  page.on("request", (r) => {
    if (!asset(r)) return;
    coming.add(r);
    changed = Date.now();
  });
  page.on("requestfinished", done);
  page.on("requestfailed", done);
  /** Wait until nothing has been loading for `quiet` ms, `limit` ms at most. */
  return async (quiet, limit) => {
    const until = Date.now() + limit;
    while ((coming.size > 0 || Date.now() - changed < quiet) && Date.now() < until) {
      await page.waitForTimeout(250);
    }
  };
}

/** Seconds before each try: a busy server builds the scene slower. */
const WAITS_S = [5, 5, 10, 20, 20, 30];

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
    const loaded = watchLoading(page);
    await page.goto(`${origin}/project/${encodeURIComponent(project)}`);
    await page.getByText("Settings", { exact: true }).first().click({ timeout: 120_000 });
    const button = page.getByRole("button", { name: "Export GLB" });
    await button.waitFor({ timeout: 120_000 });
    // The export waits for the scene's models itself, but the editor builds the house over the
    // first frames: on a busy server it exports before some walls, or anything, is there. Check
    // the file against the project and export again until every part is in. Textures unpacked
    // from the furniture's models come in later and unannounced: a file is ready when the next
    // export has no more of them, or a piece is exported plain white.
    const parts = await projectParts(origin, project);
    let missing = parts;
    let pictures = -1;
    let ready = false;
    for (const wait of WAITS_S) {
      await page.waitForTimeout(wait * 1_000);
      // a finish whose texture is still loading is exported as plain white
      await loaded(3_000, 90_000);
      const [download] = await Promise.all([
        page.waitForEvent("download", { timeout: 300_000 }),
        // while an export runs the button waits, and a busy server is slow to answer
        button.click({ timeout: 120_000 }),
      ]);
      await download.saveAs(out);
      const gltf = readGltf(out);
      const before = pictures;
      pictures = (gltf.images || []).length;
      missing = [...missingParts(gltf, parts), ...bareSurfaces(gltf)];
      ready = missing.length === 0 && pictures === before;
      if (ready) break;
    }
    if (!ready) {
      fs.rmSync(out, { force: true });
      // Shown to the person who asked for the photo, after «3D-модель не выгрузилась:».
      const what = [...new Set(missing.map(([, type]) => PARTS[type]))].join(", ") || "отделка";
      throw new Error(`редактор не достроил сцену (${what}). Повторите снимок.`);
    }
  } finally {
    await browser.close();
  }
})().catch((error) => {
  const text = String(error && error.message ? error.message : error).split("\n")[0];
  const slow = /Timeout \d+ms exceeded/.test(text);
  console.error(slow ? "редактор не ответил вовремя, сервер занят. Повторите снимок позже." : text);
  process.exit(1);
});
