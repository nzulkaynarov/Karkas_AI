// Builds the screen mockups: node docs/design/mockups/build.mjs <out-dir> [--only=File,File]
// Writes <out>/project/*.dc.html + canvas.json (the design canvas), <out>/twin/*.html and <out>/png/*.png.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { BOARDS, dcHtml, twinHtml } from "./lib.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const out = path.resolve(process.argv[2] ?? "out");
const only = (process.argv.find((a) => a.startsWith("--only=")) ?? "").slice(7).split(",").filter(Boolean);

export const PAGES = [
  ["map", "0. Карта: путь, правила, масштаб, участники, макеты"],
  ["start", "1. Вход, объекты, люди"],
  ["ai", "2. ИИ-ГИП"],
  ["project", "3. Проект: задания, модель, команда, архив"],
  ["collab", "4. Замечания и решения"],
  ["client", "5. Заказчик: показ, подпись стадий, цена"],
  ["exec", "6. Исполнители: исходные, вопросы, результат"],
  ["build", "7. Стройка, независимый контроль, сдача"],
  ["supply", "8. Цены, закупка, проверка листа"],
  ["phone", "9. Телефон"],
];
for (const f of fs.readdirSync(HERE).filter((f) => /^screens-.*\.mjs$/.test(f)).sort()) await import(path.join(HERE, f));

const boards = BOARDS.filter((b) => !only.length || only.includes(b.file.replace(".dc.html", "")));
for (const d of ["project", "twin", "png"]) fs.mkdirSync(path.join(out, d), { recursive: true });
for (const b of boards) fs.writeFileSync(path.join(out, "twin", b.file.replace(".dc.html", ".html")), twinHtml(b));

const require = createRequire(path.resolve(HERE, "../../../web/package.json"));
const { chromium } = require("@playwright/test");
const cache = path.join(os.homedir(), ".cache/ms-playwright");
const exe = fs.readdirSync(cache).filter((d) => d.startsWith("chromium-")).sort().map((d) => path.join(cache, d, "chrome-linux/chrome")).filter((p) => fs.existsSync(p)).pop();
const browser = await chromium.launch({ executablePath: exe });
const heights = {};
for (const b of boards) {
  const page = await browser.newPage({ viewport: { width: b.w, height: b.fixed ? 844 : 800 } });
  await page.goto(`file://${path.join(out, "twin", b.file.replace(".dc.html", ".html"))}`);
  await page.evaluate(() => Promise.race([document.fonts.ready, new Promise((r) => setTimeout(r, 4000))]));
  heights[b.file] = await page.evaluate(() => document.documentElement.scrollHeight);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  if (overflow > 0) console.log(`WIDE ${b.file}: +${overflow}px`);
  await page.screenshot({ path: path.join(out, "png", b.file.replace(".dc.html", ".png")), fullPage: true });
  await page.close();
}
await browser.close();

const index = {
  v: 3,
  createdOnFiles: { v: 1, at: new Date().toISOString() },
  title: "Karkas Desk — экраны и процессы",
  launch: { view: "canvas", page: "map" },
  pages: PAGES.map(([id, name]) => ({ id, name })),
  boards: {},
  order: [],
  notes: {},
  // Set when the canvas carries a copy of the design system: KARKAS_DS_ARTIFACT=<its address>.
  designSystems: process.env.KARKAS_DS_ARTIFACT
    ? [{ title: "Каркас", namespace: "karkas", artifact: process.env.KARKAS_DS_ARTIFACT, version: process.env.KARKAS_DS_VERSION ?? null, copiedAt: new Date().toISOString() }]
    : [],
};
if (!only.length) {
  for (const [id, name] of PAGES) {
    let x = 0;
    for (const b of BOARDS.filter((b) => b.page === id)) {
      const h = heights[b.file];
      index.boards[b.file] = { x, y: 0, w: b.w, h, title: b.title, page: id, ...(b.fixed ? {} : { expand: "fill" }), ...(b.interactive ? { is_interactive: true } : {}) };
      index.order.push(b.file);
      fs.writeFileSync(path.join(out, "project", b.file), dcHtml(b, h));
      x += b.w + 80;
    }
    index.notes[`t-${id}`] = { x: 0, y: -300, text: name, kind: "title1", maxW: Math.max(1200, x - 80), page: id };
  }
  fs.writeFileSync(path.join(out, "project", "canvas.json"), JSON.stringify(index, null, 1));
}
console.log(`${boards.length} boards`, JSON.stringify(heights));
