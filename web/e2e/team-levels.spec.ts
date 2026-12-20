import { expect, type Browser, type Page, test } from "@playwright/test";

/**
 * Under each access level, every section a person sees opens without a refusal (plan
 * package 2.7). It adds team members, so it runs only against a portal on the test
 * database with sign-in on: KARKAS_E2E_GIP_TOKEN (and KARKAS_E2E_GUEST_TOKEN for the client).
 */
const GIP_TOKEN = process.env.KARKAS_E2E_GIP_TOKEN ?? "";
const GUEST_TOKEN = process.env.KARKAS_E2E_GUEST_TOKEN ?? "";
const LEVELS = ["lead", "section", "reviewer", "executor"] as const;

function watchRefusals(page: Page): string[] {
  const refused: string[] = [];
  page.on("response", (r) => {
    if (r.url().includes("/api/") && [401, 403].includes(r.status())) refused.push(`${r.status()} ${r.url()}`);
  });
  return refused;
}

async function walkSections(page: Page): Promise<string[]> {
  const rail = page.getByRole("navigation", { name: "Разделы" }).first();
  await expect(rail).toBeVisible();
  const names = (await rail.getByRole("link").allInnerTexts()).map((t) => t.split("\n")[0].trim()).filter(Boolean);
  for (const name of names) {
    await rail.getByRole("link", { name, exact: false }).first().click();
    await page.waitForLoadState("networkidle");
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
  }
  return names;
}

async function memberSession(browser: Browser, baseURL: string, access: string): Promise<Page> {
  const gip = { Authorization: `Bearer ${GIP_TOKEN}` };
  const context = await browser.newContext({ baseURL });
  const page = await context.newPage();
  const name = `Проверка ${access} ${Date.now()}`;
  const added = await page.request.post("/api/team/members", {
    headers: gip,
    data: { kind: "person", name, works_as: "Специалист", sections: ["design"], access },
  });
  expect(added.ok()).toBe(true);
  const id = (await added.json()).members.find((m: { name: string }) => m.name === name).id;
  const invite = await page.request.post(`/api/team/members/${id}/invite`, { headers: gip });
  const { link } = await invite.json();
  await page.goto(new URL(link).pathname);
  await expect(page.getByRole("heading", { name: "Вас пригласили в объект" })).toBeVisible();
  await page.getByRole("button", { name: "Войти в объект" }).click();
  await expect(page.getByRole("heading", { name: "Мои дела", level: 1 })).toBeVisible();
  return page;
}

test.describe("Access levels walk without a refusal", () => {
  test.skip(!GIP_TOKEN, "Needs KARKAS_E2E_GIP_TOKEN on a portal with the test database");

  for (const access of LEVELS) {
    test(`level ${access}`, async ({ browser, baseURL }) => {
      const page = await memberSession(browser, baseURL!, access);
      const refused = watchRefusals(page);
      const sections = await walkSections(page);
      expect(sections).toContain("Команда");
      // Only the one who leads the object changes the team; others see no such buttons.
      await page.getByRole("navigation", { name: "Разделы" }).first().getByRole("link", { name: "Команда" }).click();
      const add = page.getByRole("button", { name: "Добавить участника" });
      if (access === "lead") {
        await add.click();
        await expect(page.getByRole("dialog", { name: "Добавить участника" })).toBeVisible();
        await page.getByRole("button", { name: "Отмена" }).click();
      } else {
        await expect(add).toHaveCount(0);
      }
      expect(refused).toEqual([]);
      await page.context().close();
    });
  }

  test("level client", async ({ page }) => {
    test.skip(!GUEST_TOKEN, "Needs KARKAS_E2E_GUEST_TOKEN");
    const refused = watchRefusals(page);
    const res = await page.request.post("/api/auth/login", { data: { token: GUEST_TOKEN } });
    expect(res.ok()).toBe(true);
    await page.goto("/");
    const sections = await walkSections(page);
    expect(sections).not.toContain("Команда");
    expect(refused).toEqual([]);
  });
});
