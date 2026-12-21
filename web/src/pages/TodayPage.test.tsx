import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AskContext } from "@/lib/ask";
import { AuthContext } from "@/lib/auth";
import { TodayPage } from "@/pages/TodayPage";
import type { AuthMe, IssueSummary } from "@/types/api";

const LOCATION = {
  room_num: 8,
  element_mark: "О8",
  plan_x_mm: null,
  plan_y_mm: null,
  sheet_pkg: null,
  sheet_file: null,
  sheet_page: null,
  sheet_x: null,
  sheet_y: null,
};

function issue(overrides: Partial<IssueSummary>): IssueSummary {
  return {
    id: 1,
    number: "№1",
    title: "Фартук упирается в окно",
    status: "proposed",
    location: LOCATION,
    ball: { key: "role:gip", label: "ГИП" },
    ball_is_mine: true,
    author_name: "Прораб",
    origin_domain: "D01_Architecture_Layout",
    affected_domains: [],
    red_zone: false,
    blocks_work: false,
    due_date: null,
    overdue: false,
    affects_price: false,
    affects_time: false,
    can_close: false,
    proposal_id: "p1",
    resolved_versions: [],
    comment_count: 0,
    attachment_count: 0,
    has_proposal: false,
    took_part: true,
    created_at: "2026-12-20T08:00:00Z",
    updated_at: "2026-12-20T08:00:00Z",
    ...overrides,
  };
}

const RESPONSES: Record<string, unknown> = {
  "/api/passport": { object_name: "Дом мечты", project_code: "KRK-001" },
  "/api/issues": [
    issue({}),
    issue({ id: 2, number: "№2", title: "Розетка у мойки", status: "open", ball_is_mine: false, ball: { key: "domain:D02_Electrical_Automation", label: "Электрика" } }),
    issue({ id: 3, number: "№3", title: "Закрытое", status: "resolved" }),
  ],
  "/api/lidar/scans": [
    {
      scan_id: "lidar-0000000b",
      filename: "scan.zip",
      room_num: 8,
      walls_count: 4,
      walls: [],
      matches: [
        { delta_width_mm: 35, delta_height_mm: 0, delta_sill_mm: null },
        { delta_width_mm: 5, delta_height_mm: -10, delta_sill_mm: 0 },
      ],
      usdz_saved_name: null,
      poka_yoke_notice: "",
      created_at: "2026-12-20T07:00:00Z",
      demo: false,
      applied_at: null,
    },
    { scan_id: "lidar-0000000a", room_num: 8, matches: [], created_at: "2026-12-19T07:00:00Z", demo: true, applied_at: null },
  ],
  "/api/geometry/eh-section": {
    opening_records: [
      { mark: "Д5", status: "sketchup" },
      { mark: "О8", status: "замер" },
      { mark: "Д6", status: "решение" },
    ],
  },
  "/api/tasks": [
    { id: 4, title: "Электрика: щит и линии", domain_label: "Электрика", state_label: "Проверка", due_date: null, my_turn: true },
    { id: 5, title: "Отопление: петли", domain_label: "Отопление", state_label: "Работа", due_date: null, my_turn: false },
  ],
  "/api/ai/routines": { digest: { at: "2026-12-20T13:00:00Z", text: "Главное сегодня: протокол замера от электриков.", wait: "" } },
  "/api/activity": [
    { kind: "package", title: "Общестрой · v1.3", detail: "Выпущен черновик", at: "2026-12-20T06:36:27Z", link: "/documents?pkg=PKG_04_General_Works" },
  ],
};

function renderAs(user: AuthMe, ask: () => void = () => undefined) {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const body = RESPONSES[String(input)];
    return new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 404 });
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ user, logout: () => undefined }}>
        <AskContext.Provider value={ask}>
          <MemoryRouter>
            <TodayPage />
          </MemoryRouter>
        </AskContext.Provider>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

describe("Today", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows the ГИП their decisions, pending scans and unmeasured openings", async () => {
    renderAs({ name: "ГИП", role: "gip", role_label: "ГИП", auth_enabled: true });

    const mine = await screen.findByRole("region", { name: "Ждёт вас" });
    await waitFor(() => expect(within(mine).getByText("Фартук упирается в окно")).toBeInTheDocument());
    expect(within(mine).getByRole("link", { name: "Посмотреть и решить" })).toHaveAttribute("href", "/issues/1");
    await waitFor(() =>
      expect(within(mine).getByText("Скан загружен: размеров расходится с моделью — 1")).toBeInTheDocument(),
    );
    expect(within(mine).getByRole("link", { name: "Сравнить" })).toHaveAttribute("href", "/source?tab=measurements&scan=lidar-0000000b");
    await waitFor(() => expect(within(mine).getByText("Д5 — размеры предварительные")).toBeInTheDocument());
    expect(within(mine).queryByText("Закрытое")).not.toBeInTheDocument();

    const waiting = screen.getByRole("region", { name: "Вы ждёте других" });
    expect(within(waiting).getByText("№2 Розетка у мойки")).toBeInTheDocument();
    expect(within(waiting).getByText("Ход: Электрика")).toBeInTheDocument();

    const feed = screen.getByRole("region", { name: "Что изменилось" });
    await waitFor(() => expect(within(feed).getByText("Общестрой · v1.3")).toBeInTheDocument());
    expect(screen.getByText("Дом мечты · KRK-001")).toBeInTheDocument();
  });

  it("puts the assignments whose move is yours first and the ИИ-ГИП's summary with a way to ask", async () => {
    const ask = vi.fn();
    renderAs({ name: "ГИП", role: "gip", role_label: "ГИП", auth_enabled: true }, ask);
    const mine = await screen.findByRole("region", { name: "Ждёт вас" });
    await waitFor(() => expect(within(mine).getByText("Электрика: щит и линии")).toBeInTheDocument());
    expect(within(mine).queryByText("Отопление: петли")).not.toBeInTheDocument();
    expect(within(mine).getAllByRole("link")[0]).toHaveAttribute("href", "/tasks/4");
    expect(await screen.findByText("Главное сегодня: протокол замера от электриков.")).toBeInTheDocument();
    screen.getByRole("button", { name: "Сказать или написать ИИ-ГИП" }).click();
    expect(ask).toHaveBeenCalled();
  });

  it("keeps the client's screen to their own moves without field tasks", async () => {
    renderAs({ name: "Заказчик", role: "guest", role_label: "Заказчик", auth_enabled: true });

    const mine = await screen.findByRole("region", { name: "Ждёт вас" });
    await waitFor(() => expect(within(mine).getByText("Фартук упирается в окно")).toBeInTheDocument());
    expect(within(mine).queryByText(/Скан загружен/)).not.toBeInTheDocument();
    expect(within(mine).queryByText(/размеры предварительные/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Новое замечание" })).not.toBeInTheDocument();
    expect(screen.queryByText("Сводка ИИ-ГИП")).not.toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Вы ждёте других" })).getByText("Никого не ждёте.")).toBeInTheDocument();
  });
});
