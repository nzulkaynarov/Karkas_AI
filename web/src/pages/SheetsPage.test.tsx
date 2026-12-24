import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SheetsPage } from "@/pages/SheetsPage";
import type { SiteSheets } from "@/types/api";

const sheets: SiteSheets = {
  title: "Электрика",
  release: 2,
  made_at: "2026-12-27T08:00:00+00:00",
  replaced_at: null,
  pages: 22,
  sheets: true,
  url: "/api/site/abc/album",
};

function show(answer: SiteSheets | null) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      answer
        ? new Response(JSON.stringify(answer), { status: 200, headers: { "Content-Type": "application/json" } })
        : new Response(JSON.stringify({ detail: "По этой ссылке листов нет." }), { status: 404 }),
    ),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/s/abc"]}>
        <Routes>
          <Route path="/s/:code" element={<SheetsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("SheetsPage", () => {
  it("opens the sheets of the release that was handed over", async () => {
    show(sheets);
    expect(await screen.findByRole("heading", { name: "Электрика" })).toBeInTheDocument();
    expect(screen.getByText("Выпуск 2")).toBeInTheDocument();
    expect(screen.getByText("Один файл PDF, страниц: 22")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Открыть листы" })).toHaveAttribute("href", "/api/site/abc/album");
    expect(screen.queryByText(/Листы заменены/)).not.toBeInTheDocument();
    expect(screen.getByText(/Наведите на него камеру/)).toBeInTheDocument();
  });

  it("says that the sheets were replaced, and the client's album has no codes to check", async () => {
    show({ ...sheets, title: "Альбом проекта", sheets: false, replaced_at: "2026-12-27T09:00:00+00:00" });
    expect(await screen.findByText(/Альбом заменён 27 декабря/)).toBeInTheDocument();
    expect(screen.getByText(/Теперь действует выпуск 2\. По прежним распечаткам не работайте\./)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Открыть альбом" })).toBeInTheDocument();
    expect(screen.queryByText(/Наведите на него камеру/)).not.toBeInTheDocument();
  });

  it("says plainly that the link opens nothing any more", async () => {
    show(null);
    expect(await screen.findByRole("heading", { name: "Ссылка больше не действует" })).toBeInTheDocument();
    expect(screen.getByText("Попросите новую у того, кто её дал.")).toBeInTheDocument();
  });
});
