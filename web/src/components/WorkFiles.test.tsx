import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type * as React from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { WorkFiles } from "@/components/WorkFiles";
import { AuthContext } from "@/lib/auth";
import type { AuthMe, PlotObject, WorkFilesView, WorkReturn } from "@/types/api";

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

const SAUNA: PlotObject = {
  name: "Сауна и хозблок",
  kind: "object",
  note: "141 предмет в 15 группах. Полы и настилы 27,3 м².",
  since: "2026-12-26T08:16:42+00:00",
  file_at: "2026-12-26T08:16:42+00:00",
  files: [
    { name: "Сауна.ifc", url: "/api/objects/file/Сауна и хозблок/Сауна.ifc", view: false },
    { name: "Сауна_план.pdf", url: "/api/objects/file/Сауна и хозблок/Сауна_план.pdf", view: true },
  ],
  waiting: null,
};
const KITCHEN: PlotObject = {
  name: "Летняя кухня с мангалом",
  kind: "zone",
  note: "Пока зона: место на участке 8,0 × 2,9 м, без проработки.",
  since: "",
  file_at: "",
  files: [],
  waiting: null,
};

function respond(files: WorkFilesView, objects: PlotObject[] = [], jobs: unknown[] = []) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    if (url === "/api/work-files") return new Response(JSON.stringify(files));
    if (url === "/api/objects") return new Response(JSON.stringify({ objects, note: "" }));
    if (url === "/api/jobs") return new Response(JSON.stringify(jobs));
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

  it("lists the objects of the plot: what stands by its file, and the zones that wait", async () => {
    respond(view(null), [SAUNA, KITCHEN]);
    wrap(FOREMAN, <WorkFiles />);
    expect(await screen.findByRole("heading", { name: "Объекты участка" })).toBeInTheDocument();
    expect(await screen.findByText(/в модели участка с 26 декабря/)).toBeInTheDocument();
    expect(screen.getByText(/141 предмет в 15 группах.*Файл автора от 26 декабря/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Сауна_план\.pdf/ })).toHaveAttribute("target", "_blank");
    expect(screen.getByLabelText("Вернуть новый файл: Сауна и хозблок")).toHaveAttribute("accept", ".ifc");
    expect(screen.getByLabelText("Вернуть файл объекта: Летняя кухня с мангалом")).toBeInTheDocument();
  });

  it("names the portal of a building that is led as an object of its own", async () => {
    const own = { name: "Сауна и хозблок", code: "KRK-002", http: 8202, https: 8602 };
    respond(view(null), [{ ...SAUNA, own }, KITCHEN]);
    wrap(FOREMAN, <WorkFiles />);
    const link = await screen.findByRole("link", { name: "Сауна и хозблок (KRK-002)" });
    // the same server the page came from, on the object's own port
    expect(link).toHaveAttribute("href", `http://${window.location.hostname}:8202/`);
    expect(screen.getByText(/ведутся в его собственном портале/)).toBeInTheDocument();
    expect(screen.getAllByText(/ведутся в его собственном портале/)).toHaveLength(1);
  });

  it("says why an object's file was not taken", async () => {
    const failed = { id: "job-1", status: "failed", progress_pct: 10, step_message: "", error: "Файл «кухня.ifc» не читается." };
    const fetched = respond(view(null), [KITCHEN], [failed]);
    wrap(FOREMAN, <WorkFiles />);
    const input = await screen.findByLabelText("Вернуть файл объекта: Летняя кухня с мангалом");
    fireEvent.change(input, { target: { files: [new File(["x"], "кухня.ifc")] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Файл «кухня.ifc» не читается.");
    const sent = fetched.mock.calls.find(([url]) => String(url) === "/api/objects/returns");
    expect((sent?.[1]?.body as FormData).get("name")).toBe("Летняя кухня с мангалом");
  });

  it("writes an object into the plot only after the confirmation, with the setting the ГИП named", async () => {
    const waiting = came({
      section: "object",
      number: 5,
      files: [{ name: "Сауна_2.ifc", url: "/api/objects/returns/5/file/Сауна_2.ifc", view: false }],
      parts: [{ key: "setting", title: "Обстановка из файла: на участок только по вашему слову", lines: ["Отмостка"] }],
      choices: { remove_missing: false, windows: false, new: ["Отмостка"], missing: 2 },
    });
    const fetched = respond(view(null), [{ ...SAUNA, waiting }]);
    wrap(GIP, <WorkFiles />);
    expect(await screen.findByText("Сауна и хозблок: что изменено в возвращённом файле")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Взять на участок из обстановки файла: Отмостка"));
    expect(screen.getByLabelText(/Убрать с участка всё, чего в новом файле нет\s*: 2/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Внести в модель участка" }));
    expect(await screen.findByText("Изменение модели участка")).toBeInTheDocument();
    expect(screen.getByText("Старый дом, пакеты и смета не меняются.")).toBeInTheDocument();
    expect(fetched.mock.calls.some(([url]) => String(url).endsWith("/apply"))).toBe(false);
    fireEvent.click(screen.getByLabelText(/подтверждаю изменение модели участка/));
    fireEvent.click(screen.getByRole("button", { name: "Подтвердить и пересобрать" }));
    await waitFor(() =>
      expect(fetched.mock.calls.some(([url]) => String(url) === "/api/objects/returns/5/apply")).toBe(true),
    );
    const sent = fetched.mock.calls.find(([url]) => String(url) === "/api/objects/returns/5/apply");
    expect(JSON.parse(String(sent?.[1]?.body))).toMatchObject({
      confirm_base_geometry: true,
      new: ["Отмостка"],
      remove_missing: false,
    });
  });
});
