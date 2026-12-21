import { expect, type Page, test } from "@playwright/test";

const E2E_TOKEN = process.env.KARKAS_E2E_TOKEN ?? "";

async function login(page: Page) {
  expect(E2E_TOKEN, "Set KARKAS_E2E_TOKEN or a foreman entry in KARKAS_AUTH_TOKENS").not.toBe("");
  const res = await page.request.post("/api/auth/login", { data: { token: E2E_TOKEN } });
  expect(res.ok()).toBe(true);
}

test.describe("Karkas Desk v0.2 E2E (authenticated)", () => {
  test.beforeEach(async ({ page }) => {
    await login(page);
  });

  test("My work shows the foreman's queue and the change feed; former addresses redirect", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Мои дела", level: 1 })).toBeVisible();
    await expect(page.getByRole("region", { name: "Ждёт вас" })).toBeVisible();
    const feed = page.getByRole("region", { name: "Что изменилось" });
    await expect(feed.getByRole("link").first()).toBeVisible();
    const rail = page.getByRole("navigation", { name: "Разделы" }).first();
    for (const name of ["Обзор", "Задания", "Модель", "Документы", "Замечания", "Исходные"]) {
      await expect(rail.getByRole("link", { name })).toBeVisible();
    }

    await page.goto("/packages");
    await expect(page).toHaveURL(/\/documents$/);
    await page.goto("/rfc");
    await expect(page).toHaveURL(/\/issues$/);
    await page.goto("/intake");
    await expect(page).toHaveURL(/\/source$/);
    await page.goto("/plan?issue=1");
    await expect(page).toHaveURL(/\/model\?issue=1&tab=plan$/);
    await page.goto("/documents?pkg=PKG_03_Fabrication");
    await expect(page).toHaveURL(/\/documents\/PKG_03_Fabrication$/);
  });

  test("Tasks: stages of the object template, the rules on the help page; results tab in Documents", async ({
    page,
  }) => {
    await page.goto("/tasks");
    await expect(page.getByRole("heading", { name: "Задания", level: 1 })).toBeVisible();
    const tabs = page.getByRole("tablist", { name: "Задания" });
    await expect(tabs.getByRole("tab", { name: /Стадия «Проект»/ })).toBeVisible();
    await expect(tabs.getByRole("tab", { name: /Ждут меня/ })).toBeVisible();
    // The rules of work are on «Как это устроено», not on the working screen (plan Ш2).
    await expect(page.getByRole("link", { name: /Как это устроено/ })).toBeVisible();
    // The foreman does not issue assignments: that is the ГИП's.
    await expect(page.getByRole("button", { name: "Выдать задание" })).toHaveCount(0);

    await page.goto("/documents?tab=results");
    await expect(page.getByRole("tab", { name: /Результаты заданий/, selected: true })).toBeVisible();
  });

  test("The ИИ-ГИП desk: instruct, waiting for approval, in work, done; no model names", async ({
    page,
  }) => {
    await page.goto("/");
    const rail = page.getByRole("navigation", { name: "Разделы" }).first();
    await rail.getByRole("link", { name: /ИИ-ГИП/ }).click();
    await expect(page).toHaveURL(/\/ai$/);
    await expect(page.getByRole("heading", { name: "ИИ-ГИП", level: 1 })).toBeVisible();
    await expect(page.getByLabel("Что поручить")).toBeVisible();
    await expect(page.getByText(/Часто поручают на стадии/)).toBeVisible();
    for (const title of ["Ждёт решения", "В работе", "Сделано"]) {
      await expect(page.getByRole("heading", { name: title })).toBeVisible();
    }
    await expect(page.locator("body")).not.toContainText(/luna-|sonnet|opus|gemini/i);
  });

  test("Overview shows the object and its figures; datasheets are searched on Sources", async ({
    page,
  }) => {
    const budget = (await (await page.request.get("/api/budget")).json()) as {
      grand_total_usd: number;
      packages_total: number;
    };
    await page.goto("/overview");
    await expect(page.getByRole("heading", { name: "Дом мечты в Янгибазаре", level: 1 })).toBeVisible();
    await expect(page.getByText(`${Math.round(budget.grand_total_usd).toLocaleString("ru-RU")} $`)).toBeVisible();
    await expect(page.getByText(`из ${budget.packages_total}`).first()).toBeVisible();

    await page.goto("/source?tab=datasheets");
    await page.getByLabel("Что найти").fill("котёл 28 кВт");
    await expect(page.getByText("KRK001_Ref_Boiler28kW_BKN150L_DRAFT.pdf").first()).toBeVisible({
      timeout: 20_000,
    });
  });

  test("Documents show the D05 views; Sources compare a scan with the model", async ({ page }) => {
    await page.goto("/documents?tab=views");
    const visualImgs = page.locator('a[href^="/api/visuals/files/"] img');
    await expect(visualImgs).toHaveCount(3);
    for (let i = 0; i < 3; i++) {
      await expect
        .poll(async () =>
          visualImgs.nth(i).evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth > 0),
        )
        .toBe(true);
    }

    await page.goto("/source?tab=measurements");
    await page.getByRole("button", { name: "Показать пример скана" }).click();
    await expect(page.getByText(/1360 × 1420/)).toBeVisible();
    await expect(page.getByText(/±20 мм/)).toBeVisible();

    // Base Geometry Lock: accepting a scan opens the confirmation dialog (cancel, never apply).
    await page.getByRole("button", { name: "Принять замер и пересобрать проект" }).click();
    await expect(page.getByRole("dialog")).toContainText("Изменение обмеров дома");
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
    await page.getByRole("tab", { name: "План" }).click();
    await expect(page).toHaveURL(/tab=plan/);
    await page.getByRole("button", { name: "Замечание на плане" }).click();

    const plan = page.getByRole("img", { name: "План Старого дома" });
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
    // Openings are listed with their sources on «Исходные → Обмеры» and open on the plan.
    await page.goto("/source?tab=measurements");
    await page.getByRole("link", { name: "О8 на плане" }).click();
    await expect(page).toHaveURL(/\/model\?tab=plan&element=/);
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

  test("A package page previews its BOM; the AI lead engineer prepares a change from any page", async ({
    page,
  }) => {
    await page.goto("/documents");
    await page.getByRole("link", { name: /Изделия/ }).click();
    await expect(page).toHaveURL(/\/documents\/PKG_03_Fabrication$/);
    // Sheets of the workbook are named in words (plan Ш1).
    await expect(page.getByRole("button", { name: /Ведомость материалов/ })).toBeVisible();
    await expect(page.getByText(/WIN-AL-RAL7024/)).toBeVisible();

    // Read-only proposal check (do NOT click apply!)
    await page.getByRole("button", { name: /Поручить ИИ-ГИП или спросить/ }).click();
    const assistant = page.getByRole("dialog");
    await assistant.getByRole("button", { name: "Кухня пом. 8: длина гарнитура 3800 мм" }).click();
    await expect(
      assistant.getByText("Обновить параметры кухни КХ-1", { exact: true }),
    ).toBeVisible({ timeout: 60_000 });
    await expect(assistant.getByRole("cell", { name: "3800" })).toBeVisible();
  });

  test("Model: photos and the takeoff come from the Pascal model; the old furnish address leads there", async ({
    page,
  }) => {
    test.setTimeout(240_000);
    await page.goto("/furnish");
    await expect(page).toHaveURL(/\/model$/);

    // Own models: everyone sees and downloads them; only the ГИП uploads.
    await page.getByRole("tab", { name: "Свои модели" }).click();
    const own = page.getByRole("region", { name: "Свои модели" });
    await expect(own).toBeVisible();
    await expect(own.getByRole("button", { name: "Загрузить" })).toHaveCount(0);

    await page.getByRole("tab", { name: "Ведомость по модели" }).click();
    const takeoff = page.getByRole("region", { name: "Ведомость по модели" });
    await expect(takeoff.getByRole("link", { name: /Скачать ведомость/ })).toBeVisible({ timeout: 30_000 });

    // The foreman photographs a room: the server exports the model and Blender renders it.
    await page.getByRole("tab", { name: "Фото" }).click();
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
    const viewer = page.frameLocator('iframe[title^="3D-модель"]');
    // Pascal's own viewer lists the rooms of the house with their areas.
    await expect(viewer.getByText("Котельная 28 кВт").first()).toBeVisible({ timeout: 90_000 });
    await expect(page.getByRole("link", { name: "Открыть редактор" })).toHaveCount(0);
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
    await tabs.getByRole("link", { name: "Модель" }).click();
    await expect(page).toHaveURL(/\/model$/);
    await page.getByRole("tab", { name: "План" }).click();
    await expect(page.getByText("Коснитесь помещения или проёма.")).toBeVisible();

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
    await expect(page.getByText("Изделия и мебель").first()).toBeVisible();
    await expect(page.getByText(/Черновик/).first()).toBeVisible();
    await expect(page.getByLabel("Токен доступа")).toHaveCount(0);
  });
});
