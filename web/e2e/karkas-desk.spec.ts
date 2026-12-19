import { expect, test } from "@playwright/test";

test.describe("Karkas Desk v0.2 E2E", () => {
  test("Step 1 displays passport, 4/4 packages, master budget and datasheet RAG search", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(page.getByText("Дом мечты в Янгибазаре")).toBeVisible();
    await expect(page.getByText("Пакетов готово: 4 / 4")).toBeVisible();
    await expect(page.getByText(/43,049\.96/)).toBeVisible();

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
    await page.goto("/");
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
  });

  test("Step 3 previews PKG_03 BOM and AI Copilot prepares update_fabrication diff", async ({
    page,
  }) => {
    await page.goto("/");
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

  test("Mobile QR status page renders PKG_03 DRAFT status cleanly", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/status/PKG_03_Fabrication/v1.0");
    await expect(page.getByText("PKG_03_Fabrication").first()).toBeVisible();
    await expect(page.getByText(/ЧЕРНОВИК/).first()).toBeVisible();
  });
});
