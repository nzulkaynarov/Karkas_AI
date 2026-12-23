import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type * as React from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Releases } from "@/components/Releases";
import { ShownProject } from "@/components/ShownProject";
import { AuthContext } from "@/lib/auth";
import type { AuthMe, ReleaseSummary } from "@/types/api";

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

const release = (number: number, over: Partial<ReleaseSummary> = {}): ReleaseSummary => ({
  number,
  by: "ГИП",
  at: "2026-12-20T09:20:00+00:00",
  note: number === 2 ? "После правок" : "",
  packages: { PKG_01_Electrical: `v1.${6 + number}` },
  clashes: number === 2 ? ["№ 39 Розетка, Детская: закрыт прибором «Радиатор»"] : [],
  files: 48,
  broken: [],
  albums: [{ key: "PKG_01_Electrical", title: "Электрика" }],
  ...over,
});

/** Answers by address; records what was posted. */
function serve(answers: Record<string, unknown>) {
  const posted: { url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") posted.push({ url, body: JSON.parse(String(init.body)) });
      const found = Object.entries(answers).find(([address]) => url === address);
      return new Response(JSON.stringify(found ? found[1] : { detail: "нет" }), { status: found ? 200 : 404 });
    }),
  );
  return posted;
}

afterEach(() => vi.unstubAllGlobals());

describe("Releases", () => {
  const two = {
    "/api/releases": [release(2), release(1)],
    "/api/releases/1/compare/2": {
      a: 1,
      b: 2,
      files: [{ path: "03_DELIVERABLES/PKG_01_Electrical/04_BOM_Spec.xlsx", group: "Пакеты", change: "изменён" }],
      lines: [{ package: "PKG_01_Electrical", name: "Розетка, мест 2", was: 17, now: 18, money: 12 }],
      money: 12,
      packages: {},
    },
  };

  it("shows the releases with their albums and what the latest one changed", async () => {
    serve(two);
    wrap(FOREMAN, <Releases />);
    expect(await screen.findByRole("heading", { name: "Выпуск 2" })).toBeInTheDocument();
    expect(screen.getByText(/«После правок»/)).toBeInTheDocument();
    expect(screen.getByText("Электрика v1.8")).toBeInTheDocument();
    expect(await screen.findByText(/Розетка, мест 2 — 17 → 18, \+12 USD/)).toBeInTheDocument();
    expect(screen.getByText("Разница сметы: +12 USD")).toBeInTheDocument();
    const albums = screen.getAllByRole("link", { name: "Альбом заказчику, один PDF" });
    expect(albums[0]).toHaveAttribute("href", "/api/releases/2/album/client");
    expect(screen.getAllByRole("link", { name: "Подрядчику: Электрика" })[1]).toHaveAttribute(
      "href",
      "/api/releases/1/album/PKG_01_Electrical",
    );
    // the clashes written into the release open in place
    fireEvent.click(screen.getByRole("button", { name: "показать" }));
    expect(screen.getByText(/№ 39 Розетка, Детская/)).toBeInTheDocument();
    // only the one who leads the object makes a release
    expect(screen.queryByRole("button", { name: "Допустить выпуск" })).not.toBeInTheDocument();
  });

  it("names a release whose kept files were changed", async () => {
    serve({ "/api/releases": [release(1, { broken: ["a.pdf: изменён после выпуска"] })] });
    wrap(FOREMAN, <Releases />);
    expect(await screen.findByText("Изменено файлов после выпуска: 1")).toBeInTheDocument();
  });

  it("the ГИП approves a release after seeing what goes into it", async () => {
    const posted = serve({
      "/api/releases": [],
      "/api/releases/next": {
        number: 1,
        packages: { PKG_01_Electrical: "v1.8" },
        titles: { PKG_01_Electrical: "Электрика" },
        clashes: ["№ 78 Розетка, Кухня: 446 мм от прибора «Мойка кухни»"],
      },
    });
    wrap(GIP, <Releases />);
    expect(await screen.findByText(/Выпусков ещё нет/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Допустить выпуск" }));
    expect(await screen.findByRole("heading", { name: "Допустить выпуск 1?" })).toBeInTheDocument();
    expect(screen.getByText(/Они останутся записаны в выпуске/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Зачем этот выпуск (необязательно)"), {
      target: { value: "Перед электромонтажом" },
    });
    const buttons = screen.getAllByRole("button", { name: "Допустить выпуск" });
    fireEvent.click(buttons[buttons.length - 1]);
    await waitFor(() => expect(posted).toEqual([{ url: "/api/releases", body: { note: "Перед электромонтажом" } }]));
  });
});

describe("ShownProject", () => {
  it("shows the client the latest release and nothing before the first one", async () => {
    serve({ "/api/shown": { number: null } });
    const { container, unmount } = wrap(FOREMAN, <ShownProject />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
    unmount();
    serve({
      "/api/shown": {
        number: 2,
        at: "2026-12-20T09:20:00+00:00",
        views: [{ name: "01_air.png", title: "Участок сверху" }],
        model: "",
        rooms: [
          { number: 1, name: "Детская", area_m2: 17.63 },
          { number: 2, name: "Ванная", area_m2: 5.48 },
        ],
        total_usd: 46637,
        contingency_pct: 15,
        accuracy: "класс 4 · −20…+30 %",
      },
    });
    wrap(FOREMAN, <ShownProject />);
    expect(await screen.findByText("Выпуск 2. Всё на этой странице — из него.")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Участок сверху" })).toHaveAttribute("src", "/api/shown/file/01_air.png");
    expect(screen.getByText("1. Детская — 17,6 м²")).toBeInTheDocument();
    expect(screen.getByText("Всего помещений: 2, 23,1 м².")).toBeInTheDocument();
    expect(screen.getByText(/с запасом 15 % · класс 4/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Альбом одним файлом" })).toHaveAttribute("href", "/api/shown/album");
  });
});
