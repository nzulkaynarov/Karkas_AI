import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DecisionPanel, EffectPanel } from "@/components/ProposalPanel";
import { ProposalForm } from "@/components/proposals";
import { AuthContext } from "@/lib/auth";
import type { AuthMe, EhOpeningItem, IssueDetail, IssueProposal } from "@/types/api";

const O8: EhOpeningItem = {
  record_id: "EH_E1_Wall_04_Opening_03",
  element_name: "EH_E1_Window_08",
  mark: "О8",
  wall_id: "EH_E1_Wall_04",
  room_nums: [8],
  fill_kind: "окно",
  offset_mm: 1200,
  width_mm: 1333,
  height_mm: 1509,
  sill_mm: 988,
  status: "замер",
  source: "LiDAR",
  note: "",
};

const PROPOSAL: IssueProposal = {
  id: 7,
  kind: "update_opening",
  element_mark: "О8",
  record_id: O8.record_id,
  changes: [{ field: "sill_mm", label: "низ", before: 988, after: 860 }],
  impacts: ["Модель дома: проём О8 в dream_home.ifc, план и 3D-превью пересоберутся."],
  red_zone_note: "Меняется проём в стене: это правка базовой геометрии дома.",
  note: "Опустить окно под столешницу",
  author_name: "Прораб",
  author_role: "foreman",
  status: "pending",
  job_id: null,
  error: "",
  created_at: "2026-12-20T08:00:00Z",
  decided_at: null,
  decided_by: null,
  ai_summary: "",
  ai_summary_at: null,
  ai_summary_wait: "",
  ai_summary_working: false,
};

const EFFECT = {
  rows: [
    { what: "Ведомость окон и дверей", domain: "Изделия и мебель", effect: "О8: новый размер", needs_signature: false },
    { what: "Проём в стене: перемычка и кладка", domain: "Конструкции", effect: "Нужна подпись инженера", needs_signature: true },
  ],
  budget_delta_usd: 36.25,
  budget_delta_with_reserve_usd: 41.69,
  budget_basis: "окно О8: 2,01 → 2,26 м²",
  schedule_days: null,
  schedule_note: "графика работ пока нет: срок не считается",
  packages: ["Электрика", "Изделия и мебель"],
  packages_issued: 0,
  size_now: "1333 × 1509 мм, низ 988 мм",
  size_source: "Замер на объекте",
  element_label: "О8 · окно, пом. 8",
};

function issue(proposals: IssueProposal[]): IssueDetail {
  return {
    id: 12,
    number: "№12",
    title: "Фартук упирается в окно",
    status: "proposed",
    location: {
      room_num: 8,
      element_mark: "О8",
      plan_x_mm: null,
      plan_y_mm: null,
      sheet_pkg: null,
      sheet_file: null,
      sheet_page: null,
      sheet_x: null,
      sheet_y: null,
    },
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
    proposal_id: "7",
    resolved_versions: [],
    comment_count: 0,
    attachment_count: 0,
    has_proposal: false,
    took_part: true,
    created_at: "2026-12-20T08:00:00Z",
    updated_at: "2026-12-20T08:00:00Z",
    description: "",
    participants: [],
    events: [],
    proposals,
  };
}

function renderAs(user: AuthMe, ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ user, logout: () => undefined }}>
        <MemoryRouter>{ui}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

const GIP: AuthMe = { name: "ГИП", role: "gip", role_label: "ГИП", auth_enabled: true };
const FOREMAN: AuthMe = { name: "Прораб", role: "foreman", role_label: "Прораб", auth_enabled: true };

function mockFetch(handler: (url: string, init?: RequestInit) => unknown) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const body = handler(String(input), init) ?? { opening_records: [O8] };
    return new Response(JSON.stringify(body), { status: 200 });
  });
}

describe("Proposals", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows what changes by the trial recalculation and the ИИ-ГИП's summary", async () => {
    mockFetch((url) => (url.endsWith("/effect") ? EFFECT : undefined));
    renderAs(
      FOREMAN,
      <EffectPanel issue={issue([PROPOSAL])} proposal={{ ...PROPOSAL, ai_summary: "Проём не начат." }} />,
    );
    expect(await screen.findByText("+ 36 $")).toBeInTheDocument();
    expect(screen.getByText(/с резервом \+ 42 \$/)).toBeInTheDocument();
    expect(screen.getByText("графика работ пока нет: срок не считается")).toBeInTheDocument();
    expect(screen.getByText("Нужна подпись инженера")).toBeInTheDocument();
    expect(screen.getByText("Проём не начат.")).toBeInTheDocument();
  });

  it("offers a retry when the summary waits for the gateway", async () => {
    const fetchMock = mockFetch((url) =>
      url.endsWith("/effect") ? EFFECT : url.endsWith("/summary") ? issue([PROPOSAL]) : undefined,
    );
    renderAs(
      FOREMAN,
      <EffectPanel
        issue={issue([PROPOSAL])}
        proposal={{ ...PROPOSAL, ai_summary_wait: "Шлюз моделей недоступен. Повторите." }}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Повторить" }));
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/proposals/7/summary"))).toBe(true),
    );
  });

  it("lets the ГИП accept only after both confirmations when a wall is touched", async () => {
    const fetchMock = mockFetch((url) =>
      url.endsWith("/effect")
        ? EFFECT
        : url.endsWith("/decision")
          ? issue([{ ...PROPOSAL, status: "applying" }])
          : undefined,
    );
    renderAs(GIP, <DecisionPanel issue={issue([PROPOSAL])} proposal={PROPOSAL} />);
    expect(await screen.findByText("Затронутое посчитано")).toBeInTheDocument();
    expect(screen.getByText("Сводки нет")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Принять и пересобрать документы" }));
    const accept = screen.getByRole("button", { name: "Да, принять изменение" });
    expect(accept).toBeDisabled();
    const [checked, engineer] = screen.getAllByRole("checkbox");
    fireEvent.click(checked);
    expect(accept).toBeDisabled();
    fireEvent.click(engineer);
    fireEvent.click(accept);

    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/decision"))).toBe(true),
    );
    const call = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/decision"));
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      decision: "accept",
      confirm_base_geometry: true,
    });
  });

  it("shows the foreman that the decision is the ГИП's", () => {
    mockFetch(() => undefined);
    renderAs(FOREMAN, <DecisionPanel issue={issue([PROPOSAL])} proposal={PROPOSAL} />);
    expect(screen.getByText("Решение принимает ГИП. Вопросы — в переписке ниже.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Принять и пересобрать документы" })).not.toBeInTheDocument();
  });

  it("fills the sizes the assistant read from the issue text", async () => {
    mockFetch((url) =>
      url.endsWith("/assist")
        ? {
            element_mark: "О8",
            width_mm: null,
            height_mm: 1400,
            sill_mm: 1000,
            changes: [],
            source: "llm",
            model: "ollama_chat/qwen2.5-coder:7b",
          }
        : undefined,
    );
    renderAs(
      FOREMAN,
      <ProposalForm record={O8} issueId={12} onDone={() => undefined} onCancel={() => undefined} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Заполнить по тексту замечания" }));
    await waitFor(() => expect(screen.getByLabelText("Низ от пола, мм")).toHaveValue(1000));
    expect(screen.getByLabelText("Высота, мм")).toHaveValue(1400);
    expect(screen.getByLabelText("Ширина, мм")).toHaveValue(Math.round(O8.width_mm));
    expect(screen.getByRole("status")).toHaveTextContent("Проверьте размеры");
  });

  it("sends only the changed dimensions", async () => {
    const fetchMock = mockFetch((url) => (url.endsWith("/proposals") ? issue([PROPOSAL]) : undefined));
    const onDone = vi.fn();
    renderAs(
      FOREMAN,
      <ProposalForm record={O8} issueId={12} onDone={onDone} onCancel={() => undefined} />,
    );
    const submit = screen.getByRole("button", { name: "Отправить на решение" });
    expect(submit).toBeDisabled(); // nothing changed yet

    fireEvent.change(screen.getByLabelText("Низ от пола, мм"), { target: { value: "860" } });
    fireEvent.change(screen.getByLabelText("Почему"), { target: { value: "Под столешницу" } });
    fireEvent.click(submit);

    await waitFor(() => expect(onDone).toHaveBeenCalledWith(12));
    const call = fetchMock.mock.calls.find(([u]) => String(u) === "/api/issues/12/proposals");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      element_mark: "О8",
      note: "Под столешницу",
      sill_mm: 860,
    });
  });
});
