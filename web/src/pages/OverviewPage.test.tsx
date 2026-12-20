import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AuthContext } from "@/lib/auth";
import { OverviewPage } from "@/pages/OverviewPage";
import type { AuthMe, ObjectStage } from "@/types/api";

const GIP: AuthMe = { name: "Алишер Юсупов", role: "gip", role_label: "ГИП", auth_enabled: true };

const NAMES = ["Идея", "Обмер", "Проект", "Согласование", "Подготовка", "Стройка", "Сдача", "Гарантия"];

function stage(overrides: Partial<ObjectStage>): ObjectStage {
  return {
    stages: NAMES.map((name, i) => ({
      key: `s${i}`,
      name,
      state: i < 2 ? "done" : i === 2 ? "current" : "next",
    })),
    current: "s2",
    current_name: "Проект",
    next: "s3",
    next_name: "Согласование",
    gates: [
      {
        key: "no_open_issues",
        title: "Нет открытых замечаний",
        state: "wait",
        detail: "Открыто 1: №12",
        links: [{ label: "№12 Окно О8", to: "/issues/12" }],
      },
      {
        key: "engineer_signatures",
        title: "Подписи инженера по отмеченным узлам",
        state: "sign",
        detail: "Ждут подписи: №12 Окно О8",
        links: [{ label: "№12 Окно О8", to: "/issues/12" }],
      },
      { key: "model_fresh", title: "Модель и виды собраны из текущих обмеров", state: "ok", detail: "", links: [] },
    ],
    can_advance: false,
    can_change: true,
    history: [],
    ...overrides,
  };
}

function renderWith(current: ObjectStage) {
  const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (url === "/api/object/stage" && init?.method === "POST") {
      return new Response(JSON.stringify({ ...current, current: "s3", current_name: "Согласование" }));
    }
    if (url === "/api/object/stage") return new Response(JSON.stringify(current));
    if (url === "/api/ai/desk")
      return new Response(
        JSON.stringify({
          stage_label: "Проект",
          waiting: [],
          working: [],
          done: [],
          classes: [],
          quick: [{ key: "day_summary", title: "Сводка за день", class_label: "Быстрое" }],
          gateway_ready: true,
        }),
      );
    if (url === "/api/issues" || url.startsWith("/api/activity")) return new Response("[]");
    return new Response("{}");
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ user: GIP, logout: () => undefined }}>
        <MemoryRouter>
          <OverviewPage />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
  return fetchMock;
}

describe("Overview", () => {
  afterEach(() => vi.restoreAllMocks());

  it("keeps the move closed while a gate fails and links every gate to what fails it", async () => {
    renderWith(stage({}));
    const move = await screen.findByRole("button", { name: /Перейти к стадии «Согласование»/ });
    expect(move).toBeDisabled();
    expect(screen.getByText("Проект").closest("li")).toHaveAttribute("aria-current", "step");
    expect(screen.getByText("Нужна подпись инженера")).toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: "№12 Окно О8" });
    expect(links.map((a) => a.getAttribute("href"))).toEqual(["/issues/12", "/issues/12"]);
    expect(screen.getByText("Кнопка перехода откроется, когда все условия выполнены")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Подготовить сводку" })).toBeInTheDocument();
  });

  it("moves on after the confirmation once every gate holds", async () => {
    const fetchMock = renderWith(
      stage({ can_advance: true, gates: [{ key: "model_fresh", title: "Модель", state: "ok", detail: "", links: [] }] }),
    );
    const move = await screen.findByRole("button", { name: /Перейти к стадии «Согласование»/ });
    await waitFor(() => expect(move).toBeEnabled());
    fireEvent.click(move);
    const go = screen.getByRole("button", { name: "Перейти" });
    expect(go).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(go);
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([u, i]) => String(u) === "/api/object/stage" && i?.method === "POST"),
      ).toBe(true),
    );
    const call = fetchMock.mock.calls.find(([u, i]) => String(u) === "/api/object/stage" && i?.method === "POST");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ to: "s3", note: "" });
  });
});
