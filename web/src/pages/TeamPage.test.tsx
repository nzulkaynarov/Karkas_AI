import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { JoinPage } from "@/pages/JoinPage";
import { TeamPage } from "@/pages/TeamPage";
import type { TeamMember, TeamView } from "@/types/api";

const base: Omit<TeamMember, "party" | "name" | "access" | "access_label"> = {
  id: null,
  source: "team",
  kind: "person",
  contact_name: "",
  contact: "",
  works_as: "",
  sections: [],
  section_names: [],
  proxy_id: null,
  proxy_name: null,
  confirm_inputs: true,
  active: true,
  signed_in: false,
  invite_until: null,
  last_seen_at: null,
  open_tasks: 0,
};

function view(canEdit: boolean): TeamView {
  return {
    can_edit: canEdit,
    levels: [
      { key: "lead", label: "Ведёт объект", hint: "" },
      { key: "section", label: "Ведёт раздел", hint: "" },
      { key: "executor", label: "Исполнитель", hint: "" },
      { key: "none", label: "Без доступа", hint: "" },
    ],
    sections: [
      { key: "design", name: "Дизайн и визуализация", origin: "template", members: 1 },
      { key: "own-1", name: "Ландшафт", origin: "added", members: 0 },
    ],
    members: [
      { ...base, party: "ai:gip", source: "ai", name: "ИИ-ГИП", access: "reviewer", access_label: "Предлагает, не допускает" },
      {
        ...base,
        id: 3,
        party: "member:3",
        name: "Камила Ахмедова",
        works_as: "Дизайнер-визуализатор",
        sections: ["design"],
        section_names: ["Дизайн и визуализация"],
        access: "section",
        access_label: "Ведёт раздел",
        signed_in: true,
        open_tasks: 1,
      },
      {
        ...base,
        id: 4,
        party: "member:4",
        kind: "company",
        name: "Цех «Мебель-Мастер»",
        contact_name: "Фаррух Валиев",
        access: "none",
        access_label: "Без доступа",
        proxy_id: 3,
        proxy_name: "Камила Ахмедова",
      },
    ],
  };
}

function renderTeam(canEdit: boolean) {
  const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (url === "/api/team/members" && init?.method === "POST") return new Response(JSON.stringify(view(canEdit)));
    if (url === "/api/team") return new Response(JSON.stringify(view(canEdit)));
    return new Response("{}");
  });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <TeamPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return fetchMock;
}

describe("Team", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows who works as what, the sections nobody covers and who enters for whom", async () => {
    renderTeam(true);
    const table = await screen.findByRole("table");
    const row = within(table).getByText("Камила Ахмедова").closest("tr")!;
    // From 1366 px in its own column; narrower, under the name (plan Ш4). CSS shows one of them.
    const worksAs = within(row).getAllByText("Дизайнер-визуализатор");
    expect(worksAs.map((el) => /wide:(hidden|table-cell)/.test(el.className))).toEqual([true, true]);
    expect(within(row).getByText(/в портале/)).toBeInTheDocument();
    expect(within(table).getByText("Без доступа · ведёт Камила Ахмедова")).toBeInTheDocument();
    // The phone shows the same people as cards.
    expect(within(screen.getByRole("list", { name: "Участники" })).getByText("Камила Ахмедова")).toBeInTheDocument();
    expect(screen.getByText("Ландшафт · никто не назначен")).toBeInTheDocument();
    expect(within(table).getByRole("link", { name: "Поручения" })).toHaveAttribute("href", "/ai");
  });

  it("adds a specialist with words of their own and their sections", async () => {
    const fetchMock = renderTeam(true);
    fireEvent.click(await screen.findByRole("button", { name: "Добавить участника" }));
    fireEvent.change(screen.getByLabelText("Имя"), { target: { value: "Тимур Алиев" } });
    fireEvent.change(screen.getByLabelText("Кем работает на объекте"), { target: { value: "Конструктор" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Ландшафт" }));
    fireEvent.change(screen.getByLabelText("Доступ"), { target: { value: "section" } });
    fireEvent.click(screen.getByRole("button", { name: "Добавить в объект" }));
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([u, i]) => String(u) === "/api/team/members" && i?.method === "POST")).toBe(true),
    );
    const call = fetchMock.mock.calls.find(([u, i]) => String(u) === "/api/team/members" && i?.method === "POST");
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      name: "Тимур Алиев",
      works_as: "Конструктор",
      sections: ["own-1"],
      access: "section",
    });
  });

  it("shows no change buttons to those who do not lead the object", async () => {
    renderTeam(false);
    await screen.findByRole("table");
    expect(screen.queryByRole("button", { name: "Добавить участника" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Изменить" })).toBeNull();
  });
});

describe("Join", () => {
  afterEach(() => vi.restoreAllMocks());

  it("signs in by the personal link under the name the person gives", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.startsWith("/api/auth/invite/"))
        return new Response(
          JSON.stringify({
            object_name: "Дом у реки",
            invited_by: "Алишер Юсупов",
            name: "Камила Ахмедова",
            works_as: "Дизайнер-визуализатор",
            access_label: "Ведёт раздел",
            expires_at: "2026-12-28T10:00:00+00:00",
          }),
        );
      return new Response(
        JSON.stringify({ name: "Камила", role: "foreman", role_label: "Ведёт раздел", auth_enabled: true }),
      );
    });
    const joined = vi.fn();
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/join/abcdefghijklmnopqrstuvwxyz"]}>
          <Routes>
            <Route path="/join/:token" element={<JoinPage onJoined={joined} />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText(/Алишер Юсупов приглашает вас как дизайнер-визуализатор/)).toBeInTheDocument();
    const name = screen.getByLabelText("Как к вам обращаться");
    await waitFor(() => expect(name).toHaveValue("Камила Ахмедова"));
    fireEvent.change(name, { target: { value: "Камила" } });
    fireEvent.click(screen.getByRole("button", { name: "Войти в объект" }));
    await waitFor(() => expect(joined).toHaveBeenCalled());
    const call = fetchMock.mock.calls.find(([u]) => String(u) === "/api/auth/join");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ token: "abcdefghijklmnopqrstuvwxyz", name: "Камила" });
  });
});
