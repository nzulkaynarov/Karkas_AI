import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { NotificationBell, NotificationsPage } from "@/pages/NotificationsPage";
import type { Notifications } from "@/types/api";

const view = (over: Partial<Notifications> = {}): Notifications => ({
  items: [
    {
      id: 3,
      kind: "ball",
      title: "Ход за вами: «Электрика: щит и линии»",
      body: "Задание № 4",
      link: "/tasks/4",
      created_at: "2026-12-21T10:15:00Z",
      read: false,
      sent: false,
      send_error: "",
    },
    {
      id: 1,
      kind: "decisions",
      title: "Замечание № 2: отклонено",
      body: "Розетка у мойки",
      link: "/issues/2",
      created_at: "2026-12-20T15:30:00Z",
      read: true,
      sent: false,
      send_error: "",
    },
  ],
  unread: 1,
  prefs: { channel: "portal", ball: true, decisions: true, documents: true, digest: false },
  telegram: { available: false, linked: false },
  answered_within_day: 3,
  answered_total: 4,
  ...over,
});

function wrap(node: React.ReactNode) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Notifications", () => {
  afterEach(() => vi.restoreAllMocks());

  it("the bell says how many are new", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(view())));
    wrap(<NotificationBell />);
    expect(await screen.findByRole("link", { name: "Уведомления: 1 новых" })).toBeInTheDocument();
  });

  it("lists new and earlier, counts answers, saves what should come", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (_u, init) =>
      new Response(JSON.stringify(init?.method === "PUT" ? view({ prefs: { ...view().prefs, digest: true } }) : view())),
    );
    wrap(<NotificationsPage />);
    expect(await screen.findByText("Ход за вами: «Электрика: щит и линии»")).toBeInTheDocument();
    expect(screen.getByText("Ждёт вас")).toBeInTheDocument();
    expect(screen.getByText("Раньше")).toBeInTheDocument();
    expect(screen.getByText("3 из 4 передач хода")).toBeInTheDocument();
    expect(screen.getByText(/У объекта ещё нет бота/)).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Telegram — сначала подключите" })).toBeDisabled();

    const save = screen.getByRole("button", { name: "Сохранить" });
    expect(save).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: "Сводка дня от ИИ-ГИП в 18:00" }));
    fireEvent.click(save);
    await waitFor(() => expect(fetchMock.mock.calls.some(([, i]) => i?.method === "PUT")).toBe(true));
    const put = fetchMock.mock.calls.find(([, i]) => i?.method === "PUT")!;
    expect(JSON.parse(String(put[1]?.body)).digest).toBe(true);
  });
});
