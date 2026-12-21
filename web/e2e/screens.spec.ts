import { type Browser, expect, type Page, test } from "@playwright/test";

/**
 * Screen sizes of the design code (plan Ш3, Ш4), read-only: nothing is sent or changed.
 * - On a phone (390×844) an irreversible action of the ГИП has no button: where a computer
 *   shows one, the phone shows the block «… — за компьютером» with «Отправить ссылку себе».
 * - On 13″ (1280×720) and 19″ (1280×1024) screens no table is wider than its frame.
 * Signs in as the ГИП: KARKAS_E2E_GIP_TOKEN.
 */
const GIP_TOKEN = process.env.KARKAS_E2E_GIP_TOKEN ?? "";

/** The buttons a phone never shows: admitting, sending, signing, deciding for a party, accepting a size. */
const IRREVERSIBLE =
  /^(Допустить|Отправить пакет|Отправить новую версию пакета|Подписать|Внести решение|Решить за сторону|Принять и пересобрать документы|Подтвердить класс|Выбрать другой)/;

async function session(browser: Browser, baseURL: string, width: number, height: number): Promise<Page> {
  const phone = width < 768;
  const context = await browser.newContext({ baseURL, viewport: { width, height }, isMobile: phone, hasTouch: phone });
  const page = await context.newPage();
  expect((await page.request.post("/api/auth/login", { data: { token: GIP_TOKEN } })).ok()).toBe(true);
  return page;
}

async function open(page: Page, path: string): Promise<void> {
  await page.goto(path);
  await page.waitForLoadState("networkidle");
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
}

/** Enabled ones only: a locked step (the gate's conditions are not met) needs no block either. */
async function irreversibleButtons(page: Page): Promise<string[]> {
  const names = await page.getByRole("button").evaluateAll((els) =>
    els
      .filter((el) => (el as HTMLElement).offsetParent !== null && !(el as HTMLButtonElement).disabled)
      .map((el) => el.textContent?.trim() ?? ""),
  );
  return names.filter((name) => IRREVERSIBLE.test(name));
}

/** Pages where the ГИП takes an irreversible step: packages, the current gate, the passport, open assignments. */
async function actionPages(page: Page): Promise<string[]> {
  const packages = (await (await page.request.get("/api/packages")).json()) as { pkg: string }[];
  const stage = (await (await page.request.get("/api/object/stage")).json()) as { current: string };
  const tasks = (await (await page.request.get("/api/tasks")).json()) as { id: number; state: string }[];
  return [
    ...packages.map((p) => `/documents/${p.pkg}`),
    `/gates/${stage.current}`,
    "/source?tab=passport",
    ...tasks.filter((t) => ["approval", "signing"].includes(t.state)).map((t) => `/tasks/${t.id}`),
  ];
}

test.describe("Screen sizes of the design code", () => {
  test.skip(!GIP_TOKEN, "Needs KARKAS_E2E_GIP_TOKEN");

  test("a phone shows the «за компьютером» block instead of irreversible buttons (plan Ш3)", async ({
    browser,
    baseURL,
  }) => {
    const desk = await session(browser, baseURL!, 1440, 900);
    const phone = await session(browser, baseURL!, 390, 844);
    const checked: string[] = [];
    for (const path of await actionPages(desk)) {
      await open(desk, path);
      const onDesk = await irreversibleButtons(desk);
      await open(phone, path);
      expect(await irreversibleButtons(phone), `${path} on a phone`).toEqual([]);
      if (onDesk.length > 0) {
        await expect(phone.getByText(/ — за компьютером$/).first(), path).toBeVisible();
        await expect(phone.getByRole("button", { name: "Отправить ссылку себе" }).first(), path).toBeVisible();
        checked.push(path);
      }
    }
    test.info().annotations.push({ type: "pages with an action", description: checked.join(", ") || "none" });
  });

  for (const [label, width, height] of [
    ["13″", 1280, 720],
    ["19″", 1280, 1024],
  ] as const) {
    test(`tables fit the frame on a ${label} screen (plan Ш4)`, async ({ browser, baseURL }) => {
      const page = await session(browser, baseURL!, width, height);
      for (const path of ["/", "/overview", "/tasks", "/documents", "/issues", "/team", "/ai", "/ai/routines", "/source"]) {
        await open(page, path);
        const cut = await page.evaluate(() => {
          const out: string[] = [];
          for (const table of document.querySelectorAll("table")) {
            if (!(table as HTMLElement).offsetParent) continue;
            let frame = table.parentElement;
            while (frame && frame !== document.body && getComputedStyle(frame).overflowX === "visible") {
              frame = frame.parentElement;
            }
            const over = table.scrollWidth - (frame?.clientWidth ?? 0);
            if (over > 1) out.push(`${table.querySelector("th")?.textContent?.trim() ?? "?"} +${over}px`);
          }
          return { page: document.documentElement.scrollWidth - window.innerWidth, tables: out };
        });
        expect(cut.page, `${path}: the page scrolls sideways`).toBeLessThanOrEqual(0);
        expect(cut.tables, `${path}: tables wider than their frame`).toEqual([]);
      }
    });
  }
});
