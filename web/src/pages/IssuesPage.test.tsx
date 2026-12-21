import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { IssuePage } from "@/pages/IssuePage";
import { IssuesPage } from "@/pages/IssuesPage";
import type { IssueDetail, IssueSummary } from "@/types/api";

const LOCATION = {
  room_num: 8,
  element_mark: "О8",
  plan_x_mm: 25400,
  plan_y_mm: -3100,
  sheet_pkg: null,
  sheet_file: null,
  sheet_page: null,
  sheet_x: null,
  sheet_y: null,
};

function summary(overrides: Partial<IssueSummary>): IssueSummary {
  return {
    id: 1,
    number: "№1",
    title: "Фартук упирается в окно",
    status: "open",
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
    proposal_id: null,
    resolved_versions: [],
    comment_count: 0,
    attachment_count: 1,
    has_proposal: false,
    took_part: true,
    created_at: "2026-12-20T08:00:00Z",
    updated_at: "2026-12-20T08:00:00Z",
    ...overrides,
  };
}

function renderAt(route: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route path="/issues" element={<IssuesPage />} />
          <Route path="/issues/:issueId" element={<IssuePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status });
}

describe("Issues", () => {
  afterEach(() => vi.restoreAllMocks());

  it("filters the list by whose move it is", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      json([
        summary({}),
        summary({ id: 2, number: "№2", title: "Розетка за шкафом", ball_is_mine: false, ball: { key: "role:foreman", label: "Прораб" } }),
        summary({ id: 3, number: "№3", title: "Старое", status: "resolved" }),
      ]),
    );
    renderAt("/issues");

    // Something waits for me: the list opens on «Ждут меня».
    await waitFor(() => expect(screen.getByText("Фартук упирается в окно")).toBeInTheDocument());
    expect(screen.queryByText("Розетка за шкафом")).not.toBeInTheDocument();
    expect(screen.getByText("Ждёт вас")).toBeInTheDocument();

    fireEvent.mouseDown(screen.getByRole("tab", { name: /Я жду других · 1/ }));
    expect(await screen.findByText("Розетка за шкафом")).toBeInTheDocument();
    expect(screen.getByText("Прораб", { selector: "td" })).toBeInTheDocument();

    fireEvent.mouseDown(screen.getByRole("tab", { name: /Все открытые · 2/ }));
    fireEvent.change(screen.getByLabelText("Поиск"), { target: { value: "розетка" } });
    expect(screen.queryByText("Фартук упирается в окно")).not.toBeInTheDocument();
    expect(screen.getByText("Розетка за шкафом")).toBeInTheDocument();

    fireEvent.mouseDown(screen.getByRole("tab", { name: /Закрытые · 1/ }));
    fireEvent.change(screen.getByLabelText("Поиск"), { target: { value: "" } });
    expect(await screen.findByText("Старое")).toBeInTheDocument();
    expect(screen.getByText("Решено")).toBeInTheDocument();
  });

  it("shows the edit path and sends a reply that passes the move", async () => {
    const detail: IssueDetail = {
      ...summary({}),
      description: "Низ окна 988 мм",
      proposals: [],
      participants: [
        { key: "role:foreman", label: "Прораб" },
        { key: "role:gip", label: "ГИП" },
      ],
      events: [
        {
          id: 1,
          kind: "created",
          author_name: "Прораб",
          author_role: "foreman",
          body: "Низ окна 988 мм",
          data: {},
          attachments: [],
          created_at: "2026-12-20T08:00:00Z",
        },
      ],
    };
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/issues/parties") {
        return json([
          { key: "role:gip", label: "ГИП" },
          { key: "role:foreman", label: "Прораб" },
        ]);
      }
      if (url === "/api/geometry/eh-section") return json({ opening_records: [] });
      if (url === "/api/issues/1/comments" && init?.method === "POST") {
        return json({ ...detail, ball: { key: "role:foreman", label: "Прораб" }, ball_is_mine: false });
      }
      return json(detail);
    });
    renderAt("/issues/1");

    await waitFor(() => expect(screen.getByText("Сейчас ваш ход")).toBeInTheDocument());
    expect(screen.getByRole("heading", { name: "Ход замечания" })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Ответить"), { target: { value: "Посмотрю на месте" } });
    await waitFor(() => expect(screen.getAllByRole("radio", { name: "Прораб" }).length).toBe(1));
    fireEvent.click(screen.getByRole("radio", { name: "Прораб" }));
    fireEvent.click(screen.getByRole("button", { name: "Отправить" }));

    await waitFor(() => expect(screen.getByText("Ход: Прораб")).toBeInTheDocument());
    const call = fetchMock.mock.calls.find(([u]) => String(u) === "/api/issues/1/comments");
    const form = call?.[1]?.body as FormData;
    expect(form.get("body")).toBe("Посмотрю на месте");
    expect(form.get("pass_ball_to")).toBe("role:foreman");
  });

  it("lets whoever holds the move mark it fixed but not close it, and shows the deadline", async () => {
    const detail: IssueDetail = {
      ...summary({ due_date: "2026-12-01", overdue: true, affects_price: true }),
      description: "",
      proposals: [],
      participants: [],
      events: [],
    };
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/issues/parties") return json([]);
      if (url === "/api/geometry/eh-section") return json({ opening_records: [] });
      if (url === "/api/issues/1" && init?.method === "PATCH") {
        return json({ ...detail, status: "fixed", ball_is_mine: false, ball: { key: "role:gip", label: "ГИП" } });
      }
      return json(detail);
    });
    renderAt("/issues/1");

    await waitFor(() => expect(screen.getByText("Срок и влияние")).toBeInTheDocument());
    expect(screen.getByText("Просрочено")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Закрыть как решённое" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Изменить" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Устранено, передать на проверку" }));

    await waitFor(() => expect(screen.getByText("Устранено, ждёт проверки")).toBeInTheDocument());
    const call = fetchMock.mock.calls.find(([u, i]) => String(u) === "/api/issues/1" && i?.method === "PATCH");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ status: "fixed" });
  });
});
