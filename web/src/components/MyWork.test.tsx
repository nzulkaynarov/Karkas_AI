import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MyWork } from "@/components/MyWork";
import { AskContext } from "@/lib/ask";
import { AuthContext } from "@/lib/auth";
import type { AuthMe, StartView } from "@/types/api";

const GIP: AuthMe = { name: "Алишер Юсупов", role: "gip", role_label: "ГИП", auth_enabled: true };
const MEMBER: AuthMe = { name: "Электрик", role: "foreman", role_label: "Ведёт раздел", auth_enabled: true };

const NOBODY: StartView = { own: [], decisions: null, next_release: null, purchase: null };

/** Answers by address; records what was sent with another method than GET. */
function serve(answers: Record<string, unknown>) {
  const sent: { method: string; url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method && init.method !== "GET") {
        sent.push({ method: init.method, url, body: typeof init.body === "string" ? JSON.parse(init.body) : null });
      }
      const found = Object.entries(answers).find(([address]) => url === address);
      return new Response(JSON.stringify(found ? found[1] : { detail: "нет" }), { status: found ? 200 : 404 });
    }),
  );
  return sent;
}

function show(user: AuthMe) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, logout: () => undefined }}>
        <MemoryRouter>
          <MyWork />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("MyWork", () => {
  it("gives the one who leads a part its files, their returns and what runs into it", async () => {
    serve({
      "/api/start": {
        ...NOBODY,
        own: [
          {
            key: "electrics",
            title: "Электрика",
            size: "122 точки",
            given_at: "2026-12-23T08:00:00+00:00",
            fresh: true,
            returned: [
              { number: 3, at: "2026-12-23T10:40:00+00:00", state: "waiting" },
              { number: 2, at: "2026-12-21T09:00:00+00:00", state: "applied" },
            ],
            clashes: ["№ 78 Розетка, Кухня: 446 мм от прибора «Мойка»"],
            clashes_all: ["№ 78 Розетка, Кухня: 446 мм от прибора «Мойка»", "№ 39 Розетка, Детская: закрыт прибором"],
          },
        ],
      },
      "/api/work-files": {
        sections: [
          {
            key: "electrics",
            title: "Электрика",
            note: "",
            files: [
              { name: "ЭО_точки.xlsx", url: "/api/work-files/file/ЭО_точки.xlsx", view: false },
              { name: "ЭО_листы.pdf", url: "/api/work-files/file/ЭО_листы.pdf", view: true },
            ],
            accepts: [".xlsx", ".csv", ".dxf"],
            several: true,
            waiting: null,
            last_applied: null,
          },
        ],
      },
    });
    show(MEMBER);
    expect(await screen.findByRole("heading", { name: "Ваш раздел: Электрика" })).toBeInTheDocument();
    expect(screen.getByText(/122 точки\. Файлы выданы 23 декабря.*; дом с тех пор не менялся\./)).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "ЭО_точки.xlsx" })).toHaveAttribute("download");
    expect(screen.getByLabelText("Вернуть файл: Электрика")).toHaveAttribute("accept", ".xlsx,.csv,.dxf");
    expect(screen.getByText("ждёт решения ГИП")).toBeInTheDocument();
    expect(screen.getByText("внесён")).toBeInTheDocument();
    expect(screen.queryByText(/№ 39 Розетка/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Все пересечения: 2" }));
    expect(screen.getByText(/№ 39 Розетка/)).toBeInTheDocument();
    // nothing of the one who leads the object, nothing of supply
    expect(screen.queryByText("Ждёт вашего решения")).not.toBeInTheDocument();
    expect(screen.queryByText(/Закупка/)).not.toBeInTheDocument();
  });

  it("gives the one who leads the object every part nobody answers for", async () => {
    const ask = vi.fn();
    serve({
      "/api/start": {
        ...NOBODY,
        own: [
          {
            key: "electrics",
            title: "Электрика",
            size: "158 точек",
            given_at: "2026-12-31T08:00:00+00:00",
            fresh: true,
            returned: [{ number: 5, at: "2026-12-31T10:40:00+00:00", state: "waiting", draft: true }],
            clashes: [],
            clashes_all: [],
            stand_in: true,
          },
        ],
        decisions: [],
        next_release: { number: 4, previous: 3, packages: [], changed: [], clashes: 0 },
      },
      "/api/work-files": {
        sections: [
          {
            key: "electrics",
            title: "Электрика",
            note: "",
            files: [{ name: "ЭО_точки.xlsx", url: "/api/work-files/file/ЭО_точки.xlsx", view: false }],
            accepts: [".xlsx", ".csv", ".dxf"],
            several: true,
            waiting: null,
            last_applied: null,
          },
        ],
      },
    });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <AuthContext.Provider value={{ user: GIP, logout: () => undefined }}>
          <AskContext.Provider value={ask}>
            <MemoryRouter>
              <MyWork />
            </MemoryRouter>
          </AskContext.Provider>
        </AuthContext.Provider>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("heading", { name: "Разделы: ведёте вы" })).toBeInTheDocument();
    expect(screen.queryByText(/Ваш раздел/)).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Электрика" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "ЭО_точки.xlsx" })).toHaveAttribute("download");
    expect(screen.getByLabelText("Вернуть файл: Электрика")).toHaveAttribute("accept", ".xlsx,.csv,.dxf");
    expect(screen.getByText(/Черновик ИИ-ГИП № 5/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Как работать с разделом" })).toHaveAttribute("href", "/help#work");
    fireEvent.click(screen.getByRole("button", { name: "Попросить правку у ИИ-ГИП" }));
    expect(ask).toHaveBeenCalledOnce();
  });

  it("shows the one who leads the object what waits and what gathered for a release", async () => {
    const sent = serve({
      "/api/start": {
        ...NOBODY,
        decisions: [
          {
            section: "electrics",
            title: "Электрика",
            number: 3,
            by: "Электрик",
            at: "2026-12-23T10:40:00+00:00",
            summary: ["Изменено: 1", "Кабель: 338 → 340 м", "Новых пересечений нет"],
            check: null,
          },
          {
            section: "water",
            title: "Отопление и вода",
            number: 4,
            by: "Сантехник",
            at: "2026-12-23T11:00:00+00:00",
            summary: ["Изменено: 2"],
            check: { task: 14, state: "approval", state_label: "Ждёт допуска", excerpt: "Правка одна, места проверены." },
          },
        ],
        next_release: {
          number: 3,
          previous: 2,
          packages: ["Электрика v1.9"],
          changed: ["Электрика v1.8 → v1.9", "Потолки (таблица)"],
          clashes: 9,
        },
      } satisfies StartView,
      "/api/ai/assignments": { id: 15 },
      "/api/releases/next": { number: 3, packages: { PKG_01_Electrical: "v1.9" }, titles: { PKG_01_Electrical: "Электрика" }, clashes: [] },
    });
    show(GIP);
    expect(await screen.findByRole("heading", { name: "Электрика: возврат № 3 от Электрик" })).toBeInTheDocument();
    expect(screen.getByText(/Изменено: 1 · Кабель: 338 → 340 м · Новых пересечений нет/)).toBeInTheDocument();
    expect(screen.getByText("ИИ-ГИП проверил: «Правка одна, места проверены.»")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Посмотреть разницу" })[0]).toHaveAttribute("href", "/model?tab=files");
    expect(screen.getByRole("link", { name: "Проверка ИИ-ГИП" })).toHaveAttribute("href", "/tasks/14");
    expect(
      screen.getByText("С выпуска 2 изменились: Электрика v1.8 → v1.9, Потолки (таблица). Пересечений разделов: 9."),
    ).toBeInTheDocument();
    // the check is given to the ИИ-ГИП as its frequent instruction
    fireEvent.click(screen.getByRole("button", { name: "Проверка ИИ-ГИП" }));
    await waitFor(() => expect(sent).toEqual([{ method: "POST", url: "/api/ai/assignments", body: { key: "return_check" } }]));
    // the release is admitted from here after the same confirmation as in «Документы»
    fireEvent.click(screen.getByRole("button", { name: "Допустить выпуск" }));
    expect(await screen.findByRole("heading", { name: "Допустить выпуск 3?" })).toBeInTheDocument();
  });

  it("says what the first release takes when there is none yet", async () => {
    serve({
      "/api/start": {
        ...NOBODY,
        decisions: [],
        next_release: { number: 1, previous: null, packages: ["Электрика v1.7", "Общестрой v1.6"], changed: [], clashes: 0 },
        purchase: { number: null },
      } satisfies StartView,
    });
    show(GIP);
    expect(await screen.findByText(/Возвращённых файлов нет\./)).toBeInTheDocument();
    expect(
      screen.getByText("Выпусков ещё нет. В первый войдут: Электрика v1.7 · Общестрой v1.6. Пересечений разделов нет."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Список закупки появится после первого выпуска/)).toBeInTheDocument();
  });

  it("shows supply what to buy by the release and which album went to whom", async () => {
    const album = (key: string, title: string, handed: unknown, newer = false) => ({ key, title, release: 2, handed, newer });
    const sent = serve({
      "/api/start": {
        ...NOBODY,
        purchase: {
          number: 2,
          previous: 1,
          packages: [
            { key: "PKG_01_Electrical", title: "Электрика", version: "v1.8", lines: 41, money: 7745.4 },
            { key: "PKG_02_MEP_HVAC", title: "Отопление и вода", version: "v1.6", lines: 36, money: 8021 },
          ],
          money: 15766.4,
          changed: [{ package: "Электрика", name: "Автомат C16 1P", was: 4, now: 6, money: 14 }],
          handed: [
            album("client", "Заказчику — альбом проекта", { release: 2, at: "2026-12-22T09:00:00+00:00", by: "Менеджер" }),
            album("PKG_01_Electrical", "Подрядчику — альбом «Электрика»", null),
            album("PKG_02_MEP_HVAC", "Подрядчику — альбом «Отопление и вода»", { release: 1, at: "2026-12-20T09:00:00+00:00", by: "Менеджер" }, true),
            album("PKG_03_Fabrication", "Подрядчику — альбом «Изделия»", { release: 1, at: "2026-12-20T09:00:00+00:00", by: "Менеджер" }),
          ],
        },
      },
      "/api/handed": [],
      "/api/handed/client/2": [],
    });
    show(MEMBER);
    expect(await screen.findByRole("heading", { name: "Закупка по выпуску 2" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Скачать список закупки, XLSX" })).toHaveAttribute("href", "/api/purchase/xlsx");
    const row = screen.getByRole("row", { name: /Электрика v1\.8/ });
    expect(within(row).getByText("41")).toBeInTheDocument();
    expect(within(row).getByText(/7\s745 \$/)).toBeInTheDocument();
    expect(screen.getByText(/Электрика: Автомат C16 1P — 4 → 6, \+14 USD/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Подрядчику — альбом «Электрика»" })).toHaveAttribute(
      "href",
      "/api/releases/2/album/PKG_01_Electrical",
    );
    expect(screen.getByText("есть выпуск новее")).toBeInTheDocument();
    // a later release that left the package as it was asks for nothing
    expect(screen.getByText(/, выпуск 1, отдан 20 декабря.* · в выпуске 2 альбом тот же/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "отметить «отдан»" }));
    fireEvent.click(screen.getAllByRole("button", { name: "снять отметку" })[0]);
    await waitFor(() =>
      expect(sent).toEqual([
        { method: "POST", url: "/api/handed", body: { album: "PKG_01_Electrical", release: 2 } },
        { method: "DELETE", url: "/api/handed/client/2", body: null },
      ]),
    );
    expect(screen.getByRole("button", { name: "отметить «отдан» выпуск 2" })).toBeInTheDocument();
  });

  it("gives the link of a handed album: to copy, as a code, and another one", async () => {
    const link = { path: "/s/abcdef123456", url: "https://portal.test/s/abcdef123456", opened_at: null };
    const sent = serve({
      "/api/start": {
        ...NOBODY,
        purchase: {
          number: 1,
          packages: [],
          money: 0,
          changed: [],
          handed: [
            { key: "client", title: "Заказчику — альбом проекта", release: 1, handed: null, newer: false, link: null },
            {
              key: "PKG_01_Electrical",
              title: "Подрядчику — альбом «Электрика»",
              release: 1,
              handed: { release: 1, at: "2026-12-20T09:00:00+00:00", by: "Менеджер" },
              newer: false,
              link,
            },
          ],
        },
      },
      "/api/handed/PKG_01_Electrical/link": [],
    });
    show(MEMBER);
    expect(await screen.findByText(/Ссылка для телефона:/)).toHaveTextContent("ещё не открывали");
    expect(screen.getAllByText(/Ссылка для телефона:/)).toHaveLength(1); // only what was handed over
    // the browser gives no clipboard here: the link itself is shown to copy by hand
    fireEvent.click(screen.getByRole("button", { name: "скопировать" }));
    expect(await screen.findByText(link.url)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "показать код для камеры" }));
    expect(screen.getByAltText("Код ссылки для камеры телефона")).toHaveAttribute(
      "src",
      "/api/handed/PKG_01_Electrical/code?123456",
    );
    fireEvent.click(screen.getByRole("button", { name: "сменить ссылку" }));
    expect(screen.getByText(/Прежняя ссылка перестанет открываться\./)).toBeInTheDocument();
    expect(sent).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Сменить" }));
    await waitFor(() =>
      expect(sent).toEqual([{ method: "POST", url: "/api/handed/PKG_01_Electrical/link", body: null }]),
    );
  });
});
