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

  test("Model: photos and the takeoff come from the Pascal model; the old furnish address leads there", async ({
    page,
  }) => {
    test.setTimeout(240_000);
    await page.goto("/furnish");
    await expect(page).toHaveURL(/\/model$/);
    await page.getByRole("button", { name: /Обмер LiDAR/ }).first().click();
    await page.getByRole("button", { name: "3D-модель (Pascal)" }).click();

    // Own models: everyone sees and downloads them; only the ГИП uploads.
    const own = page.getByRole("region", { name: "Свои модели" });
    await expect(own).toBeVisible();
    await expect(own.getByRole("button", { name: "Загрузить" })).toHaveCount(0);

    const takeoff = page.getByRole("region", { name: "Ведомость по модели" });
    await expect(takeoff.getByRole("link", { name: /Скачать ведомость/ })).toBeVisible({ timeout: 30_000 });

    // The foreman photographs a room: the server exports the model and Blender renders it.
    const photos = page.getByRole("region", { name: "Фото модели" });
    const view = photos.getByLabel("Вид");
    await expect(view.locator("option", { hasText: "Внутри: Кухня" })).toHaveCount(1, { timeout: 30_000 });
    await view.selectOption({ label: "Внутри: Кухня" });
    await photos.getByRole("button", { name: "Сделать фото" }).click();
    await expect(photos.getByRole("status")).toHaveText("Фото готово.", { timeout: 180_000 });
    const shot = photos.getByRole("img", { name: /Внутри: Кухня/ }).first();
    await expect(shot).toBeVisible();
    expect(await shot.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(1920);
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
