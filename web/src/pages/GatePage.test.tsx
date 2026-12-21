import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GatePage } from "@/pages/GatePage";
import type { StageGateView } from "@/types/api";

const STAGES = ["Обращение", "Задание", "Концепция"].map((name, i) => ({
  key: `s${i}`,
  name,
  state: (i < 2 ? "done" : "current") as "done" | "current",
  number: i,
  outcome: "",
  signers: ["Заказчик"],
  package: [],
}));

const GATE: StageGateView = {
  stage: "s2",
  stage_name: "Концепция",
  number: 2,
  outcome: "Планировка и облик объекта.",
  state: "current",
  next_name: "Проект",
  opened_at: "2026-12-02T09:00:00Z",
  stages: STAGES,
  gates: [
    { key: "tasks_approved", title: "Все задания стадии допущены к подписи", state: "ok", detail: "Готово 1 из 1", links: [] },
    {
      key: "outcome_signed",
      title: "Итог стадии подписан снаружи: заказчик",
      state: "sign",
      detail: "Пакет v1 устарел: отправьте новую версию",
      links: [{ label: "Ворота стадии", to: "/gates/s2" }],
    },
  ],
  parts: [{ key: "task:4", label: "Планировка", detail: "v2 · сделал Рустам Каримов", ready: true, kind: "task", files: [], link: "/tasks/4" }],
  package: {
    version: 1,
    status: "sent",
    status_label: "Устарел",
    sent_by: "Алишер Юсупов",
    sent_at: "2026-12-20T10:00:00Z",
    stale: true,
    stale_reasons: ["«Планировка» изменился после отправки"],
    inventory_url: "/api/object/gates/s2/packages/1/inventory",
    parts: [],
  },
  signers: [
    {
      key: "client",
      label: "Заказчик",
      member_name: "Азиз Рахимов",
      how: "не работает в портале, вносит тот, кто ведёт объект",
      state: "waiting",
      state_label: "Ждёт подписи",
      can_sign: false,
      can_enter: true,
      signature: null,
    },
  ],
  can_send: true,
  can_change: true,
};

function renderGate() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/gates/s2"]}>
        <Routes>
          <Route path="/gates/:stage" element={<GatePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("GatePage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows a stale package, sends a new version and enters a signature only with proof", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      calls.push({ url, init });
      return Promise.resolve(new Response(JSON.stringify(GATE), { status: 200 }));
    });
    renderGate();

    expect(await screen.findByRole("heading", { name: "Ворота 2: итог стадии «Концепция»" })).toBeInTheDocument();
    expect(screen.getByText("Пакет v1 устарел: подпись к новой версии не относится")).toBeInTheDocument();
    expect(screen.getByText("Нужна подпись")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Опись пакета v1" })).toHaveAttribute(
      "href",
      "/api/object/gates/s2/packages/1/inventory",
    );

    fireEvent.click(screen.getByRole("button", { name: "Отправить новую версию пакета" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Отправить" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/object/gates/s2/send")).toBe(true));

    fireEvent.click(screen.getByRole("button", { name: "Внести решение" }));
    const sheet = await screen.findByRole("dialog");
    const submit = within(sheet).getByRole("button", { name: "Внести решение" });
    fireEvent.click(within(sheet).getByRole("checkbox"));
    expect(submit).toBeDisabled(); // no proof yet
    fireEvent.change(within(sheet).getByLabelText("Подтверждение"), {
      target: { files: [new File(["x"], "опись.jpg", { type: "image/jpeg" })] },
    });
    expect(submit).toBeEnabled();
    fireEvent.click(submit);
    await waitFor(() => expect(calls.some((c) => c.url === "/api/object/gates/s2/sign")).toBe(true));
    const body = calls.find((c) => c.url === "/api/object/gates/s2/sign")!.init!.body as FormData;
    expect(body.get("signer")).toBe("client");
    expect(body.get("decision")).toBe("signed");
    expect(body.getAll("files")).toHaveLength(1);
  });

  it("lets a reviewer return the package with the norm, the place and the deadline", async () => {
    const reviewerGate: StageGateView = {
      ...GATE,
      package: { ...GATE.package!, stale: false, status_label: "На подписи", stale_reasons: [] },
      signers: [
        {
          ...GATE.signers[0],
          key: "control",
          label: "Независимый контроль",
          member_name: "Олег Ли",
          how: "подписывает сам в портале",
          can_sign: true,
          can_enter: false,
        },
      ],
      can_send: false,
      can_change: false,
    };
    const calls: { url: string; init?: RequestInit }[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      calls.push({ url, init });
      return Promise.resolve(new Response(JSON.stringify(reviewerGate), { status: 200 }));
    });
    renderGate();

    fireEvent.click(await screen.findByRole("button", { name: "Подписать итог стадии" }));
    const sheet = await screen.findByRole("dialog");
    expect(within(sheet).queryByLabelText("Подтверждение")).not.toBeInTheDocument();
    fireEvent.change(within(sheet).getByLabelText("Решение"), { target: { value: "returned" } });
    fireEvent.change(within(sheet).getByLabelText("Замечания"), { target: { value: "Нет класса ответственности" } });
    fireEvent.change(within(sheet).getByLabelText("Норма"), { target: { value: "ШНК 1.03.01" } });
    fireEvent.change(within(sheet).getByLabelText("Место"), { target: { value: "Паспорт" } });
    fireEvent.change(within(sheet).getByLabelText("Срок устранения"), { target: { value: "2026-12-28" } });
    fireEvent.click(within(sheet).getByRole("button", { name: "Вернуть" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/object/gates/s2/sign")).toBe(true));
    const body = calls.find((c) => c.url === "/api/object/gates/s2/sign")!.init!.body as FormData;
    expect(body.get("decision")).toBe("returned");
    expect(body.get("norm")).toBe("ШНК 1.03.01");
    expect(body.get("place")).toBe("Паспорт");
    expect(body.get("due")).toBe("2026-12-28");
    expect(body.get("via")).toBeNull();
  });
});
