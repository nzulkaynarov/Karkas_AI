import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AiRoutinesPage } from "@/pages/AiRoutinesPage";
import type { AiRoutine, AiRoutines } from "@/types/api";

const routine = (over: Partial<AiRoutine>): AiRoutine => ({
  key: "answer",
  stages: [],
  stage_names: [],
  stage_label: "Любая стадия",
  title: "Ответ на вопрос по документам",
  when: "Исполнитель задал вопрос в задании",
  prepares: "Черновик ответа со ссылкой на документ и его версию",
  approver_label: "Кто допускает задание",
  auto: false,
  enabled: true,
  runs: 4,
  decided: 4,
  returned: 1,
  returned_pct: 25,
  last: { at: "2026-12-21T10:00:00Z", label: "Вопрос в «Электрика»", task_id: 12, wait: "" },
  ...over,
});

const view = (over: Partial<AiRoutines>): AiRoutines => ({
  items: [
    routine({}),
    routine({
      key: "daily_summary",
      title: "Сводка дня",
      when: "Каждый день, 18:00",
      auto: true,
      runs: 0,
      decided: 0,
      returned: 0,
      returned_pct: null,
      last: null,
    }),
  ],
  can_edit: true,
  digest: { day: "2026-12-21", at: "2026-12-21T13:05:00Z", text: "Сдана электрика, ждёт допуска.", wait: "" },
  ...over,
});

function renderPage() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <AiRoutinesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("AiRoutinesPage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows how each instruction goes and lets the lead engineer switch it off", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (_url, init) =>
      new Response(
        JSON.stringify(
          init?.method === "PUT" ? view({ items: [routine({ enabled: false }), view({}).items[1]] }) : view({}),
        ),
      ),
    );
    renderPage();
    const table = within(await screen.findByRole("table"));
    expect(table.getByText("Ответ на вопрос по документам")).toBeInTheDocument();
    expect(table.getByText("25% (1 из 4)")).toBeInTheDocument();
    expect(table.getByText("Сам, без допуска")).toBeInTheDocument();
    expect(screen.getByText("Сдана электрика, ждёт допуска.")).toBeInTheDocument();

    fireEvent.click(table.getByRole("button", { name: "Выключить: Ответ на вопрос по документам" }));
    await waitFor(() => expect(table.getByText("Выключено")).toBeInTheDocument());
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")!;
    expect(String(put[0])).toBe("/api/ai/routines/answer");
    expect(JSON.parse(String(put[1]?.body))).toEqual({ enabled: false });
  });

  it("has one tab per stage: an instruction on several stages shows under each", async () => {
    const items = [
      routine({}),
      routine({
        key: "layout_draft",
        title: "Черновая расстановка мебели и света",
        stages: ["concept", "project"],
        stage_names: ["Концепция", "Проект"],
        stage_label: "Концепция, Проект",
      }),
      routine({
        key: "impact",
        title: "Что заденет изменение",
        stages: ["project"],
        stage_names: ["Проект"],
        stage_label: "Проект",
      }),
    ];
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(view({ items }))));
    renderPage();
    await screen.findByRole("table");
    const names = screen.getAllByRole("tab").map((t) => t.textContent);
    expect(names).toEqual(["Все поручения · 3", "Концепция · 1", "Проект · 2", "Любая стадия · 1"]);

    const tab = screen.getByRole("tab", { name: "Проект · 2" });
    fireEvent.mouseDown(tab);
    fireEvent.click(tab);
    await waitFor(() => expect(screen.queryByText("Ответ на вопрос по документам")).toBeNull());
    const table = within(screen.getByRole("table"));
    expect(table.getByText("Черновая расстановка мебели и света")).toBeInTheDocument();
    expect(table.getByText("Что заденет изменение")).toBeInTheDocument();
  });

  it("gives no switches to those who may not change them", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(view({ can_edit: false }))));
    renderPage();
    expect(within(await screen.findByRole("table")).getByText("Ответ на вопрос по документам")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Выключить/ })).toBeNull();
  });
});
