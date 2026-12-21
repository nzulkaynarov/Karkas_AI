import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type * as React from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RoomViewsResult, ViewsBoard } from "@/components/RoomViews";
import { AuthContext } from "@/lib/auth";
import type { AuthMe, DesignViews, TaskDetail, TaskViewSlot } from "@/types/api";

const GIP: AuthMe = { name: "Алишер Юсупов", role: "gip", role_label: "ГИП", auth_enabled: true };
const GUEST: AuthMe = { name: "Заказчик", role: "guest", role_label: "Заказчик", auth_enabled: true };

function wrap(user: AuthMe, node: React.ReactNode) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, logout: () => undefined }}>
        <MemoryRouter>{node}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

function respond(routes: Record<string, unknown>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    const body = Object.entries(routes).find(([path]) => url === path)?.[1];
    return new Response(JSON.stringify(body ?? {}));
  });
}

const board = (over: Partial<DesignViews>): DesignViews => ({
  task_id: 9,
  task_title: "Дизайн и визуализация",
  made_by: "Камила Ахмедова",
  items: [
    { key: "street-s", label: "Дом с улицы", state: "approved", version: 2, image_url: "/a.png", outdated: false },
    { key: "room-z1", label: "Кухня", state: "review", version: 3, image_url: "/b.png", outdated: true },
  ],
  approved: 1,
  total: 2,
  can_show: false,
  can_change: true,
  shown: false,
  shown_at: null,
  shown_by: null,
  ...over,
});

describe("ViewsBoard", () => {
  afterEach(() => vi.restoreAllMocks());

  it("keeps the showing closed until every room's view is approved", async () => {
    respond({ "/api/design/views": board({}) });
    wrap(GIP, <ViewsBoard />);
    expect(await screen.findByText("Утверждено видов: 1 из 2")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Показать заказчику" })).toBeDisabled();
    expect(screen.getByText("На проверке")).toBeInTheDocument();
    expect(screen.getByText(/Сделаны по прежней версии модели: «Кухня»/)).toBeInTheDocument();
  });

  it("opens the showing after a confirmation", async () => {
    const fetchMock = respond({
      "/api/design/views": board({ approved: 2, can_show: true }),
      "/api/design/show": board({ approved: 2, shown: true, shown_by: "Алишер Юсупов", shown_at: "2026-12-21T10:00:00Z" }),
    });
    wrap(GIP, <ViewsBoard />);
    fireEvent.click(await screen.findByRole("button", { name: "Показать заказчику" }));
    fireEvent.click(screen.getByRole("button", { name: "Показать" }));
    expect(await screen.findByText("Заказчик видит утверждённые виды")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u, init]) => String(u) === "/api/design/show" && init?.method === "POST")).toBe(true);
  });

  it("tells the client the views are being prepared until they are shown", async () => {
    respond({ "/api/design/views": board({ items: [], task_id: null }) });
    wrap(GUEST, <ViewsBoard />);
    expect(await screen.findByText("Виды комнат готовятся")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Показать заказчику" })).toBeNull();
  });
});

describe("RoomViewsResult", () => {
  afterEach(() => vi.restoreAllMocks());

  it("hands in a new view of one room and a model photo of another", async () => {
    const slots: TaskViewSlot[] = [
      { key: "street-s", label: "Дом с улицы", file: null, version: null, image_url: null, photos: [{ id: "p1", at: "2026-12-21T09:00:00Z", image_url: "/p1.png" }] },
      { key: "room-z1", label: "Кухня", file: "Вид Кухня.png", version: 1, image_url: "/k.png", photos: [] },
    ];
    const task = { id: 9, can_submit: true, can_enter_for: false } as TaskDetail;
    const fetchMock = respond({ "/api/tasks/9/views": slots });
    const done = vi.fn();
    globalThis.URL.createObjectURL = vi.fn(() => "blob:kitchen");
    globalThis.URL.revokeObjectURL = vi.fn();
    wrap(GIP, <RoomViewsResult task={task} onDone={done} />);

    expect(await screen.findByText("видов 1 из 2")).toBeInTheDocument();
    const submit = screen.getByRole("button", { name: "Сдать на проверку" });
    expect(submit).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Фото с модели: Дом с улицы"), { target: { value: "p1" } });
    fireEvent.change(screen.getByLabelText("Свой вид: Кухня"), {
      target: { files: [new File(["png"], "kitchen.png", { type: "image/png" })] },
    });
    expect(screen.getAllByText("Новый вид, ещё не сдан")).toHaveLength(2);
    fireEvent.click(submit);

    await waitFor(() => expect(done).toHaveBeenCalled());
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST")!;
    const form = post[1]?.body as FormData;
    expect(form.get("photo:street-s")).toBe("p1");
    expect((form.get("file:room-z1") as File).name).toBe("kitchen.png");
  });
});
