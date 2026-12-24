import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type * as React from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { WorkFiles } from "@/components/WorkFiles";
import { AuthContext } from "@/lib/auth";
import type { AuthMe, WorkFilesView, WorkReturn } from "@/types/api";

const GIP: AuthMe = { name: "Алишер Юсупов", role: "gip", role_label: "ГИП", auth_enabled: true };
const FOREMAN: AuthMe = { name: "Электрик", role: "foreman", role_label: "Прораб", auth_enabled: true };

function wrap(user: AuthMe, node: React.ReactNode) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, logout: () => undefined }}>
        <MemoryRouter>{node}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

const came = (over: Partial<WorkReturn>): WorkReturn => ({
  section: "electrics",
  number: 3,
  by: "Электрик",
  at: "2026-12-20T09:20:00+00:00",
  files: [{ name: "ЭО_точки.xlsx", url: "/api/section/returns/3/file/ЭО_точки.xlsx", view: false }],
  parts: [
    { key: "changed", title: "Изменено", lines: ["№ 1 Выключатель, Гостиная: высота 900 → 950"] },
    { key: "look", title: "Посмотреть", lines: ["№ 58 Светильник, Спальня: нет на чертеже"] },
  ],
  choices: { remove_missing: true, windows: false, new: [], missing: 0 },
  blocked: "",
  applied: null,
  dismissed: null,
  ...over,
});

/** What the page of the standard reads; this screen does not show it. */
const standard = { leads: "", returns: "", makes: "", layers: [] };

const view = (waiting: WorkReturn | null, base: WorkReturn | null = null): WorkFilesView => ({
  base_layers: [],
  columns: [],
  sections: [
    {
      key: "base",
      title: "Дом и участок",
      note: "Для SketchUp.",
      files: [{ name: "Весь_участок.ifc", url: "/api/work-files/file/Весь_участок.ifc", view: false }],
      accepts: [".ifc"],
      several: false,
      waiting: base,
      last_applied: null,
      ...standard,
    },
    {
      key: "electrics",
      title: "Электрика",
      note: "122 точки.",
      files: [{ name: "ЭО_листы.pdf", url: "/api/work-files/file/ЭО_листы.pdf", view: true }],
      accepts: [".xlsx", ".csv", ".dxf"],
      several: true,
      waiting,
      last_applied: null,
      ...standard,
    },
    { key: "water", title: "Вода и отопление", note: "Файлы появятся позже.", files: [], accepts: [], several: false, waiting: null, last_applied: null, ...standard },
  ],
});

function respond(files: WorkFilesView) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    if (url === "/api/work-files") return new Response(JSON.stringify(files));
    return new Response(JSON.stringify({ id: "job-1", status: "queued" }));
  });
}

describe("WorkFiles", () => {
  afterEach(() => vi.restoreAllMocks());

  it("gives each section's files and takes a return only where the section has files", async () => {
    respond(view(null));
    wrap(FOREMAN, <WorkFiles />);
    expect(await screen.findByRole("link", { name: /Весь_участок\.ifc/ })).toHaveAttribute("download");
    expect(screen.getByRole("link", { name: /ЭО_листы\.pdf/ })).toHaveAttribute("target", "_blank");
    expect(screen.getByLabelText("Вернуть файл: Электрика")).toHaveAttribute("multiple");
    expect(screen.getByLabelText("Вернуть файл: Дом и участок")).toHaveAttribute("accept", ".ifc");
    expect(screen.queryByLabelText("Вернуть файл: Вода и отопление")).not.toBeInTheDocument();
  });

  it("shows what came back and writes it in on the word of the one who leads the object", async () => {
    const fetched = respond(view(came({})));
    wrap(GIP, <WorkFiles />);
    expect(await screen.findByText("Электрика: что изменено в возвращённом файле")).toBeInTheDocument();
    expect(screen.getByText("Ждёт вас")).toBeInTheDocument();
    expect(screen.getByText("№ 1 Выключатель, Гостиная: высота 900 → 950")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Убрать точки, которых нет на чертеже"));
    fireEvent.click(screen.getByRole("button", { name: "Внести и пересобрать пакет «Электрика»" }));
    await waitFor(() => expect(screen.getByText(/Правка вносится/)).toBeInTheDocument());
    const sent = fetched.mock.calls.find(([url]) => String(url) === "/api/section/returns/3/apply");
    expect(JSON.parse(String(sent?.[1]?.body))).toEqual({ remove_missing: true });
  });

  it("leaves the decision to the one who leads the object", async () => {
    respond(view(came({})));
    wrap(FOREMAN, <WorkFiles />);
    expect(await screen.findByText("Правку вносит ГИП.")).toBeInTheDocument();
    expect(screen.queryByText("Ждёт вас")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Внести/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Убрать точки, которых нет на чертеже")).not.toBeInTheDocument();
  });

  it("asks for the confirmation before the base is changed and says why a file cannot go in", async () => {
    const base = came({
      section: "base",
      number: 2,
      files: [{ name: "участок.ifc", url: "/api/base/returns/2/file", view: false }],
      parts: [{ key: "new", title: "Незнакомые предметы", lines: ["Основание веранды × 1"] }],
      choices: { remove_missing: false, windows: false, new: ["Основание веранды"], missing: 211 },
    });
    const fetched = respond(view(came({ blocked: "В файлах нет ни одной правки, которую можно внести." }), base));
    wrap(GIP, <WorkFiles />);
    expect(await screen.findByText("В файлах нет ни одной правки, которую можно внести.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Внести и пересобрать пакет «Электрика»" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Взять в основу новый предмет: Основание веранды"));
    fireEvent.click(screen.getByRole("button", { name: "Внести в основу и пересобрать" }));
    expect(fetched.mock.calls.some(([url]) => String(url).endsWith("/apply"))).toBe(false);
    fireEvent.click(await screen.findByLabelText(/подтверждаю изменение обмеров дома/));
    fireEvent.click(screen.getByRole("button", { name: "Подтвердить и пересобрать" }));
    await waitFor(() =>
      expect(fetched.mock.calls.some(([url]) => String(url) === "/api/base/returns/2/apply")).toBe(true),
    );
    const sent = fetched.mock.calls.find(([url]) => String(url) === "/api/base/returns/2/apply");
    expect(JSON.parse(String(sent?.[1]?.body))).toEqual({
      confirm_base_geometry: true,
      windows: false,
      new: ["Основание веранды"],
      remove_missing: false,
    });
  });
});
