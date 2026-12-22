import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TaskPage } from "@/pages/TaskPage";
import type { TaskDetail } from "@/types/api";

const RESULT = {
  version: 2,
  note: "С ведомостью",
  made_by: "Дильшод Юсупов",
  entered_by: "Алишер Юсупов",
  how: "Внёс Алишер Юсупов",
  files: [{ name: "04_BOM_Spec.xlsx", size: 5120, url: "/api/tasks/7/results/2/files/04_BOM_Spec.xlsx" }],
  checks: [
    { key: "result_files", label: "К результату приложены файлы", ok: true, detail: "Файлов: 1" },
    { key: "bom_formulas", label: "Ведомость материалов без ошибок в формулах", ok: true, detail: "" },
  ],
  status: "submitted" as const,
  return_note: "",
  submitted_at: "2026-12-20T09:40:00Z",
  approved_by: null,
  approved_at: null,
};

const TASK: TaskDetail = {
  id: 7,
  title: "Электрика",
  domain: "D02_Electrical_Automation",
  domain_label: "Электрика",
  stage: "project",
  stage_label: "Проект",
  template_key: "electrical",
  assignee: { key: "domain:D02_Electrical_Automation", label: "Электрика" },
  approver: { key: "role:gip", label: "ГИП" },
  state: "approval",
  state_label: "Ждёт допуска",
  step: 5,
  steps: 8,
  signed_by: "client",
  signed_by_label: "Заказчик",
  due_date: "2026-12-24",
  ball: { key: "role:gip", label: "ГИП" },
  my_turn: true,
  latest_version: 2,
  rework_note: "",
  updated_at: "2026-12-20T09:40:00Z",
  brief: "Щит, линии, розетки и свет по планировке.",
  issued_by: "Алишер Юсупов",
  work_hint: "Пакет собирается расчётом из модели.",
  work_link: "/documents/PKG_01_Electrical",
  inputs: [
    {
      key: "house_model",
      kind: "house_model",
      ref: null,
      label: "Модель дома по обмерам",
      version: "3f2a9c11",
      confirmed_version: "3f2a9c11",
      changed: false,
      link: "/model",
    },
  ],
  inputs_confirmed_at: "2026-12-19T08:00:00Z",
  inputs_confirmed_by: "Алишер Юсупов",
  check_names: ["result_files", "bom_formulas"],
  results: [RESULT],
  events: [],
  can_confirm_inputs: false,
  can_submit: true,
  can_decide: true,
  ai_class: null,
  ai_working: false,
};

function renderTask() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/tasks/7"]}>
        <Routes>
          <Route path="/tasks/:taskId" element={<TaskPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("TaskPage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows the eight steps, the checks by calculation and admits only after confirmation", async () => {
    const calls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      calls.push(`${init?.method ?? "GET"} ${url}`);
      const body = url.endsWith("/approve")
        ? { ...TASK, state: "signing", step: 7, ball: null, my_turn: false, can_decide: false }
        : TASK;
      return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
    });
    renderTask();

    const steps = await screen.findByRole("list", { name: "Шаги задания" });
    expect(within(steps).getAllByRole("listitem")).toHaveLength(8);
    expect(within(steps).getByText("Проверка").closest("li")).toHaveAttribute("aria-current", "step");
    expect(screen.getByText(/уйдёт пакетом на подпись: заказчик/)).toBeInTheDocument();
    expect(screen.getAllByText("Сходится")).toHaveLength(2);
    expect(screen.getByText(/сделал Дильшод Юсупов · внёс Алишер Юсупов/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Допустить v2" }));
    const dialog = await screen.findByRole("dialog");
    const approve = within(dialog).getByRole("button", { name: "Допустить" });
    expect(approve).toBeDisabled();
    fireEvent.click(within(dialog).getByRole("checkbox"));
    fireEvent.click(approve);
    await waitFor(() => expect(calls).toContain("POST /api/tasks/7/approve"));
  });

  it("asks to receive inputs again when they changed", async () => {
    const changed: TaskDetail = {
      ...TASK,
      state: "work",
      step: 2,
      results: [],
      latest_version: null,
      rework_note: "",
      can_confirm_inputs: true,
      can_decide: false,
      inputs: [{ ...TASK.inputs[0], version: "77aa0000", changed: true }],
    };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(changed), { status: 200 }));
    renderTask();

    expect(await screen.findByText("Исходные изменились после получения")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Подтвердить получение новых версий" })).toBeInTheDocument();
    expect(screen.getByText("Проверки запустятся, когда результат сдадут.")).toBeInTheDocument();
  });

  it("says the ГИП entered and admitted a result for a section without a person", async () => {
    const task: TaskDetail = {
      ...TASK,
      state: "approved",
      can_decide: false,
      results: [
        {
          ...TASK.results[0],
          made_by: "Электрика",
          status: "approved",
          approved_by: "Алишер Юсупов",
          approved_at: "2026-12-21T09:00:00Z",
          absent_section: "Электрика",
          signature: {
            signer: "state",
            signer_label: "Государственный орган",
            signer_name: "Алишер Юсупов (за сторону: человека нет)",
            decision: "signed",
            note: "",
            entered_by: "Алишер Юсупов",
            how: "Решил Алишер Юсупов за сторону: человека в команде нет",
            stand_in: true,
            proof: [],
            at: "2026-12-21T10:00:00Z",
          },
        },
      ],
    };
    vi.spyOn(globalThis, "fetch").mockImplementation(() =>
      Promise.resolve(new Response(JSON.stringify(task), { status: 200 })),
    );
    renderTask();

    expect(await screen.findByText("Внёс и допустил ГИП: в разделе «Электрика» нет человека")).toBeInTheDocument();
    expect(screen.queryByText(/сделал Электрика/)).not.toBeInTheDocument();
    expect(screen.getAllByText("Принято за сторону «Государственный орган»").length).toBeGreaterThan(0);
    expect(screen.queryByText(/^Подписал/)).not.toBeInTheDocument();
  });

  it("enters the client's signature for them only with how it came and a proof", async () => {
    const calls: { url: string; body: FormData | null }[] = [];
    const signing: TaskDetail = {
      ...TASK,
      state: "signing",
      state_label: "Ждёт подписи",
      step: 7,
      can_decide: false,
      can_enter_signature: true,
      signer_name: "Азиз Рахимов",
      results: [{ ...TASK.results[0], status: "approved", approved_by: "Алишер Юсупов", approved_at: "2026-12-21T09:00:00Z" }],
    };
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      calls.push({ url, body: (init?.body as FormData) ?? null });
      return Promise.resolve(new Response(JSON.stringify(signing), { status: 200 }));
    });
    renderTask();

    const steps = await screen.findByRole("list", { name: "Шаги задания" });
    expect(within(steps).getByText("Подпись").closest("li")).toHaveAttribute("aria-current", "step");
    expect(screen.getByText(/Подписывает заказчик: Азиз Рахимов/)).toBeInTheDocument();
    const enter = screen.getByRole("button", { name: "Внести решение" });
    expect(enter).toBeDisabled(); // no proof yet
    fireEvent.change(screen.getByLabelText("Подтверждение"), {
      target: { files: [new File(["x"], "подпись.jpg", { type: "image/jpeg" })] },
    });
    expect(enter).toBeEnabled();
    fireEvent.click(enter);
    await waitFor(() => expect(calls.some((c) => c.url === "/api/tasks/7/sign")).toBe(true));
    const sent = calls.find((c) => c.url === "/api/tasks/7/sign")!.body!;
    expect(sent.get("decision")).toBe("signed");
    expect(sent.get("via")).toBe("telegram");
    expect(sent.getAll("files")).toHaveLength(1);
  });
});
