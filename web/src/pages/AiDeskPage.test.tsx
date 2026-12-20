import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AiDeskPage } from "@/pages/AiDeskPage";
import type { AiDesk } from "@/types/api";

const ITEM = {
  id: 9,
  title: "Что мешает перейти к согласованию",
  issued_by: "Алишер Юсупов",
  state: "approval" as const,
  state_label: "На утверждении",
  class_label: "Работа",
  excerpt: "Два задания стадии ещё не утверждены.",
  checks_ok: true,
  decided_by: null,
  decision: null,
  waiting_reason: "",
  working: false,
  my_turn: true,
  updated_at: "2026-12-21T09:00:00Z",
};

const DESK: AiDesk = {
  stage_label: "Проект",
  waiting: [ITEM],
  working: [
    {
      ...ITEM,
      id: 10,
      title: "Сводка за день",
      state: "work",
      checks_ok: null,
      my_turn: false,
      waiting_reason: "Шлюз моделей недоступен. Поручение ждёт: повторите, когда шлюз ответит.",
    },
  ],
  done: [],
  waiting_oldest_at: "2026-12-21T09:00:00Z",
  done_week: 3,
  decided: 4,
  returned: 1,
  classes: [{ ai_class: "work", label: "Работа", decided: 4, returned: 1 }],
  quick: [{ key: "cross_check", title: "Проверить стыки разделов", class_label: "Большая работа" }],
  gateway_ready: true,
};

describe("AiDeskPage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows what waits for approval and instructs from the object template", async () => {
    const posts: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (init?.method === "POST") {
        posts.push(`${url} ${String(init.body ?? "")}`);
        return Promise.resolve(new Response(JSON.stringify({ id: 11 }), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify(DESK), { status: 200 }));
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/ai"]}>
          <Routes>
            <Route path="/ai" element={<AiDeskPage />} />
            <Route path="/tasks/:id" element={<p>Страница задания</p>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Что мешает перейти к согласованию")).toBeInTheDocument();
    expect(screen.getByText("Проверено расчётом")).toBeInTheDocument();
    expect(screen.getByText(/Шлюз моделей недоступен/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Повторить" })).toBeInTheDocument();
    expect(screen.getAllByText("1 из 4")).toHaveLength(2);
    // No model names on the screen.
    expect(document.body.textContent).not.toMatch(/luna|sonnet|opus|gemini/i);

    fireEvent.click(screen.getByRole("button", { name: "Проверить стыки разделов" }));
    await waitFor(() => expect(posts[0]).toContain('/api/ai/assignments {"key":"cross_check"}'));
    expect(await screen.findByText("Страница задания")).toBeInTheDocument();
  });
});
