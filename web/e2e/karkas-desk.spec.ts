import { expect, type Page, test } from "@playwright/test";

const E2E_TOKEN = process.env.KARKAS_E2E_TOKEN ?? "";

async function login(page: Page) {
  expect(E2E_TOKEN, "Set KARKAS_E2E_TOKEN or a foreman entry in KARKAS_AUTH_TOKENS").not.toBe("");
  const res = await page.request.post("/api/auth/login", { data: { token: E2E_TOKEN } });
  expect(res.ok()).toBe(true);
}

function formatUsd(value: number): string {
  return value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

test.describe("Karkas Desk v0.2 E2E (authenticated)", () => {
  test.beforeEach(async ({ page }) => {
    await login(page);
  });

  test("Today shows the foreman's queue and the change feed; old addresses redirect", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Сегодня", level: 1 })).toBeVisible();
    await expect(page.getByRole("region", { name: "Ждёт вас" })).toBeVisible();
    const feed = page.getByRole("region", { name: "Что изменилось" });
    await expect(feed.getByRole("link").first()).toBeVisible();
    await expect(page.getByRole("link", { name: "Документы" })).toBeVisible();

    await page.goto("/packages");
    await expect(page).toHaveURL(/\/documents$/);
    await page.goto("/rfc");
    await expect(page).toHaveURL(/\/issues$/);
  });

  test("Step 1 displays passport, 4/4 packages, master budget and datasheet RAG search", async ({
    page,
  }) => {
    const budget = (await (await page.request.get("/api/budget")).json()) as {
      grand_total_usd: number;
    };
    await page.goto("/model");
    await expect(page.getByText("Дом мечты в Янгибазаре").first()).toBeVisible();
    await expect(page.getByText("Пакетов готово: 4 / 4")).toBeVisible();
    await expect(page.getByText(formatUsd(budget.grand_total_usd)).first()).toBeVisible();
    await expect(page.getByText("Прораб", { exact: true })).toBeVisible();

    const searchInput = page.getByPlaceholder("Например: котёл, brief, eh_model...");
    await searchInput.fill("котёл 28 кВт");
    await expect(page.getByText("KRK001_Ref_Boiler28kW_BKN150L_DRAFT.pdf").first()).toBeVisible({
      timeout: 20_000,
    });
    await expect(page.getByText(/Docling \/ Ollama bge-m3|Локальный архив/)).toBeVisible();
  });

  test("Step 2 renders D05 1080p visuals gallery and loads LiDAR RoomPlan demo", async ({
    page,
  }) => {
    await page.goto("/model");
    await page.getByRole("button", { name: /^2\s*Обмер LiDAR и 2D\/3D/ }).click();

    await expect(
      page.getByText("Визуализация и Генплан D05_Visuals_Landscape (Blender 1920×1080)"),
    ).toBeVisible();

    const visualImgs = page.locator('a[href^="/api/visuals/files/"] img');
    await expect(visualImgs).toHaveCount(3);
    for (let i = 0; i < 3; i++) {
      await expect
        .poll(async () => {
          return visualImgs
            .nth(i)
            .evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth > 0);
        })
        .toBe(true);
    }

    await page.getByRole("button", { name: "Демо-скан Кухни (пом. 8)" }).click();
    await expect(page.getByText(/1360 × 1420/)).toBeVisible();
    await expect(page.getByText(/±20 мм/)).toBeVisible();

    // Base Geometry Lock: accepting a scan opens the confirmation dialog (cancel, never apply).
    await page.getByRole("button", { name: "Принять замер и пересобрать проект" }).click();
    await expect(page.getByRole("dialog")).toContainText("Изменение базовой геометрии");
    await expect(page.getByRole("button", { name: "Подтвердить и пересобрать" })).toBeDisabled();
    await page.getByRole("button", { name: "Отмена" }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });

  test("Tapping a window on the plan opens a new issue bound to room and element", async ({
    page,
  }) => {
    type Section = {
      openings: { name: string; kind: string; bbox: [number, number, number, number] }[];
      rooms: { num: number; bounds: [number, number, number, number] }[];
    };
    const section = (await (await page.request.get("/api/geometry/eh-section")).json()) as Section;
    const window8 = section.openings.find((o) => o.kind === "IfcWindow" && /_0?8$/.test(o.name));
    expect(window8, "window О8 in eh_section").toBeTruthy();
    const [x0, y0, x1, y1] = window8!.bbox;
    const [mx, my] = [(x0 + x1) / 2, (y0 + y1) / 2];

    await page.goto("/model");
    await page.getByRole("button", { name: /^2\s*Обмер LiDAR и 2D\/3D/ }).click();
    await page.getByRole("button", { name: "Поставить замечание" }).click();

    const plan = page.getByRole("img", { name: "Интерактивный план Старого дома EH" });
    const screen = await plan.evaluate(
      (svg: SVGSVGElement, [x, y]) => {
        const pt = new DOMPoint(x, -y).matrixTransform(svg.getScreenCTM()!);
        return { x: pt.x, y: pt.y };
      },
      [mx, my] as [number, number],
    );
    await page.mouse.click(screen.x, screen.y);

    // Draft only: the sheet is closed without sending, so the live issue store is untouched.
    const sheet = page.getByRole("dialog");
    await expect(sheet).toContainText("Новое замечание");
    // Room names come from the model (IfcSpace): «Кухня, пом. 8 · О8».
    await expect(sheet).toContainText(/Место: Кухня, пом\. 8 · О8/);
    await sheet.getByRole("button", { name: "Закрыть панель" }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });

  test("Element card shows dimensions with their source and opens the proposal form", async ({
    page,
  }) => {
    await page.goto("/model?step=2");
    await page.getByRole("button", { name: "Карточка О8" }).click();
    const card = page.getByRole("dialog");
    await expect(card.getByRole("heading", { name: "Окно О8" })).toBeVisible();
    await expect(card).toContainText("Ширина × высота");
    await expect(card).toContainText("Откуда размеры");

    // Draft only: the form is cancelled, nothing is sent.
    await card.getByRole("button", { name: "Предложить изменение" }).click();
    await expect(card.getByLabel("Низ от пола, мм")).toBeVisible();
    await expect(card.getByRole("button", { name: "Отправить на решение" })).toBeDisabled();
    await card.getByRole("button", { name: "Отмена" }).click();
    await card.getByRole("button", { name: "Закрыть панель" }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });

  test("Step 3 previews PKG_03 BOM and AI Copilot prepares update_fabrication diff", async ({
    page,
  }) => {
    await page.goto("/model");
    await page.getByRole("button", { name: /Чертежи и WireViz/ }).click();
    await page.getByRole("button", { name: "PKG_03 · Мебель / Цех" }).click();
    await page.getByRole("button", { name: "Спецификация (BOM)" }).click();

    await expect(page.getByRole("button", { name: /BOM_PKG03/ })).toBeVisible();
    await expect(page.getByText(/WIN-AL-RAL7024/)).toBeVisible();

    // Read-only proposal check (do NOT click apply!)
    await page.getByRole("button", { name: "Кухня пом. 8: длина гарнитура 3800 мм" }).click();
    await expect(
      page.getByText("Обновить параметры кухни КХ-1 (PKG_03)", { exact: true }),
    ).toBeVisible();
    await expect(page.getByRole("cell", { name: "3800" })).toBeVisible();
  });

  test("Furnish page opens the EH floor on the whole plot with named rooms and the catalog, view-only for the foreman, no external requests", async ({
    page,
  }) => {
    test.setTimeout(180_000);
    const external: string[] = [];
    page.on("request", (r) => {
      const url = new URL(r.url());
      const own = new URL(page.url() === "about:blank" ? (test.info().project.use.baseURL ?? "") : page.url());
      if (url.protocol.startsWith("http") && url.hostname !== own.hostname) external.push(r.url());
    });
    const saves: string[] = [];
    page.on("request", (r) => {
      if (r.method() === "PUT") saves.push(r.url());
    });

    await page.goto("/model");
    await page.getByRole("button", { name: /^2\s*Обмер LiDAR и 2D\/3D/ }).click();
    await page.getByRole("link", { name: "Обставить" }).click();
    await expect(page).toHaveURL(/\/furnish$/);
    await expect(page.getByRole("status").filter({ hasText: "Вариант" })).toHaveText(
      "Вариант «Основной», черновик · только просмотр, сохраняет ГИП",
      { timeout: 30_000 },
    );
    // Rooms come from IfcSpace in dream_home.ifc, converted in the browser.
    // (room labels over the scene; the room list sits behind the catalog panel)
    await expect(page.getByText("Кухня", { exact: true }).first()).toBeVisible({ timeout: 60_000 });
    // The catalog is served from the local mirror.
    // (opens once the 3D scene has loaded: slow on the software renderer)
    // (the editor speaks Russian: Pascal's catalog translated, registered as the "ru" locale)
    // (the category button's name also carries its picture's alt text: match the label)
    const bathroom = page.locator("button").filter({ hasText: /^Ванная$/ }).first();
    await expect(bathroom).toBeVisible({ timeout: 90_000 });
    await bathroom.click();
    const toilet = page.locator('img[src*="/pascal-assets/items/system/toilet/"]').first();
    await expect(toilet).toBeVisible();
    expect(await toilet.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
    // The house is actually drawn, not just its room labels: over plain http on a network
    // address the editor built nothing and the canvas showed only the sky (contrast ~6 vs ~45).
    await expect(page.getByText("3D-сцена открывается только по защищённому адресу")).toHaveCount(0);
    const shot = (await page.locator("canvas").first().screenshot()).toString("base64");
    const contrast = await page.evaluate(async (png) => {
      const img = new Image();
      img.src = `data:image/png;base64,${png}`;
      await img.decode();
      const c = document.createElement("canvas");
      c.width = img.width;
      c.height = img.height;
      const ctx = c.getContext("2d")!;
      ctx.drawImage(img, 0, 0);
      const px = ctx.getImageData(0, 0, c.width, c.height).data;
      let sum = 0;
      let sq = 0;
      const n = px.length / 4;
      for (let i = 0; i < px.length; i += 4) {
        const y = 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2];
        sum += y;
        sq += y * y;
      }
      return Math.sqrt(sq / n - (sum / n) ** 2);
    }, shot);
    expect(contrast).toBeGreaterThan(20);
    // The rest of the plot comes from the site model (yangibazar.ifc) without a warning.
    await expect(page.getByText(/Участок не показан/)).toHaveCount(0);
    // The foreman may order a Blender photo of the view (not rendered here: it would add live data).
    await expect(page.getByRole("button", { name: "Фото", exact: true })).toBeVisible();
    // «Вид»: layers by trade work for a read-only viewer too (view setting, not a scene edit).
    await page.locator("button:has(svg.lucide-layers)").first().click();
    const siteLayer = page.getByLabel(/Участок \(NH, SB, двор\)/);
    await expect(siteLayer).toBeChecked();
    await siteLayer.uncheck();
    await expect(siteLayer).not.toBeChecked();
    await siteLayer.check();
    // Read-only for the foreman: no building tools, nothing saved.
    await expect(page.getByRole("button", { name: "Выбрать" })).toHaveCount(0);
    // Issues pinned in 3D: the foreman may raise one (not sent here: it would add live data).
    await page.locator("button:has(svg.lucide-map-pin)").first().click();
    await expect(page.getByRole("button", { name: "Поставить метку" })).toBeVisible();
    // Engineering by trade: Pascal's own tools and devices; drawing is the ГИП's, the foreman
    // sees each trade alone and the takeoff the server sums from the saved variant.
    await page.locator("button:has(svg.lucide-wrench)").first().click();
    const plumbing = page.getByRole("region", { name: "Водопровод и канализация" });
    await expect(plumbing.getByRole("button", { name: "Канализационная труба" })).toBeDisabled();
    await expect(page.getByRole("region", { name: "Ведомость инженерии" })).toBeVisible();
    await plumbing.getByRole("button", { name: "Только этот раздел" }).click();
    await expect(plumbing.getByRole("button", { name: "Показать всё" })).toBeVisible();
    await plumbing.getByRole("button", { name: "Показать всё" }).click();
    // Saved views of the team open for everyone; the foreman may save one.
    await page.locator("button:has(svg.lucide-bookmark)").first().click();
    await expect(page.getByPlaceholder(/Ванная — для сантехника/)).toBeVisible();
    expect(saves).toEqual([]);
    expect(external).toEqual([]);
  });

  test("Model shows the stock Pascal viewer; the foreman cannot reach the editor", async ({ page }) => {
    // The gateway shares the sign-in with the https portal only: run with PLAYWRIGHT_BASE_URL=https://…
    test.skip(!(test.info().project.use.baseURL ?? "").startsWith("https:"), "needs the https portal");
    const access = (await (await page.request.get("/api/pascal")).json()) as {
      available: boolean;
      port: number;
      editor_path: string;
      viewer_path: string;
    };
    test.skip(!access.available, "the Pascal gateway is not configured");
    await page.goto("/model");
    await page.getByRole("button", { name: /Обмер LiDAR/ }).first().click();
    await page.getByRole("button", { name: "3D-модель (Pascal)" }).click();
    const viewer = page.frameLocator('iframe[title^="3D-модель"]');
    // Pascal's own viewer lists the rooms of the house with their areas.
    await expect(viewer.getByText("Котельная 28 кВт").first()).toBeVisible({ timeout: 90_000 });
    await expect(page.getByRole("link", { name: "Редактировать в Pascal" })).toHaveCount(0);
    // The editor's address leads a foreman back to the viewer; writing is refused.
    const host = new URL(page.url()).hostname;
    await page.goto(`https://${host}:${access.port}${access.editor_path}`);
    await expect(page).toHaveURL(new RegExp(`${access.viewer_path}$`));
    const write = await page.request.post(`https://${host}:${access.port}/api/scenes`, { data: {} });
    expect(write.status()).toBe(403);
  });

  test("Foreman role cannot trigger ГИП-only actions via the API", async ({ page }) => {
    const res = await page.request.post("/api/jobs/rebuild", {
      data: { target: "packages_only" },
    });
    expect(res.status()).toBe(403);
  });
});

test.describe("Karkas Desk on a phone (foreman on site)", () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true, isMobile: true });

  test.beforeEach(async ({ page }) => {
    await login(page);
  });

  test("Plan tab: room panel, element card and an issue queued without signal", async ({
    page,
    context,
  }) => {
    await page.goto("/");
    const tabs = page.getByRole("navigation", { name: "Разделы" }).last();
    await tabs.getByRole("link", { name: "План" }).click();
    await expect(page).toHaveURL(/\/plan$/);
    await expect(page.getByRole("heading", { name: "План дома" })).toBeVisible();

    await page.locator("svg text", { hasText: "пом. 8" }).click();
    await expect(page.getByRole("heading", { name: "Кухня, пом. 8" })).toBeVisible();
    await page.getByRole("button", { name: /Проёмы и размеры/ }).click();
    await page.getByRole("button", { name: /^О8/ }).click();
    const card = page.getByRole("dialog");
    await expect(card.getByRole("heading", { name: "Окно О8" })).toBeVisible();
    await card.getByRole("button", { name: "Оставить замечание" }).click();

    const sheet = page.getByRole("dialog").last();
    await expect(sheet).toContainText("О8");
    await expect(sheet.getByRole("button", { name: "Снять фото" })).toBeVisible();
    await sheet.getByLabel(/что не так/i).fill("[E2E] без связи");

    await context.setOffline(true);
    await sheet.getByRole("button", { name: "Отправить" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Ждут отправки" })).toBeVisible();

    // Clear the device queue before the network returns, so nothing reaches the live store.
    await page.evaluate(
      () =>
        new Promise<void>((resolve, reject) => {
          const req = indexedDB.deleteDatabase("karkas-outbox");
          req.onsuccess = () => resolve();
          req.onerror = () => reject(req.error);
        }),
    );
    await context.setOffline(false);
  });
});

test.describe("Karkas Desk public access (no login)", () => {
  test("Workspace requires login", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByLabel("Токен доступа")).toBeVisible();
    expect((await page.request.get("/api/packages")).status()).toBe(401);
  });

  test("Mobile QR status page renders the current PKG_03 draft without login", async ({
    page,
  }) => {
    const status = (await (
      await page.request.get("/api/status/PKG_03_Fabrication/v0.0")
    ).json()) as { current_draft_version: string | null };
    const version = status.current_draft_version ?? "v1.0";

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/status/PKG_03_Fabrication/${version}`);
    await expect(page.getByText("PKG_03_Fabrication").first()).toBeVisible();
    await expect(page.getByText(/ЧЕРНОВИК/).first()).toBeVisible();
    await expect(page.getByLabel("Токен доступа")).toHaveCount(0);
  });
});
