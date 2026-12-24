import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StandardPage } from "@/pages/StandardPage";
import type { WorkFilesView, WorkSection } from "@/types/api";

const part = (over: Partial<WorkSection>): WorkSection => ({
  key: "electrics",
  title: "Электрика",
  note: "122 точки.",
  files: [],
  accepts: [".xlsx", ".csv", ".dxf"],
  several: true,
  waiting: null,
  last_applied: null,
  leads: "«Электрика»",
  returns: "таблицу, чертёж или оба",
  makes: "листы ЭО, пакет «Электрика»",
  layers: ["ЭО_Розетки", "ЭО_Свет"],
  ...over,
});

const view: WorkFilesView = {
  sections: [
    part({
      key: "base",
      title: "Дом и участок",
      leads: "один автор",
      returns: "выгрузку IFC",
      makes: "план дома, виды, подложку для частей",
      layers: [],
      files: [{ name: "План_дома.dxf", url: "/api/work-files/file/План_дома.dxf", view: false }],
    }),
    part({
      files: [
        { name: "ЭО_точки.xlsx", url: "/api/work-files/file/ЭО_точки.xlsx", view: false },
        { name: "ЭО_листы.pdf", url: "/api/work-files/file/ЭО_листы.pdf", view: true },
      ],
    }),
    part({ key: "ceilings", title: "Потолки", leads: "«Общестрой»", returns: "таблицу", makes: "листы ПТ", layers: [] }),
  ],
  base_layers: ["АР_Стены", "АР_Проёмы"],
  columns: ["номер", "прибор", "высота", "новый столбец"],
};

function show() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(view), { headers: { "content-type": "application/json" } })),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <StandardPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("«Стандарт пакета»", () => {
  it("lists the parts of the package with their files as the portal has them", async () => {
    show();
    const file = await screen.findByRole("link", { name: "ЭО_точки.xlsx" });
    expect(file).toHaveAttribute("href", "/api/work-files/file/ЭО_точки.xlsx");
    expect(file).toHaveAttribute("download");
    expect(screen.getByRole("link", { name: "ЭО_листы.pdf" })).toHaveAttribute("target", "_blank");
    for (const title of ["Дом и участок", "Электрика", "Потолки"]) {
      expect(screen.getByRole("heading", { name: title, level: 3 })).toBeInTheDocument();
    }
    expect(screen.getByText("один автор")).toBeInTheDocument();
    expect(screen.getByText("листы ЭО, пакет «Электрика»")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "К файлам для работы" })).toHaveAttribute(
      "href",
      "/model?tab=files",
    );
  });

  it("names every column and layer the files really have", async () => {
    show();
    await screen.findByText("ЭО_Розетки");
    const table = screen.getByRole("heading", { name: "Таблица точек" }).closest("section")!;
    // a column the page has no words for is still named, never dropped
    for (const column of view.columns) expect(within(table).getByText(column)).toBeInTheDocument();
    expect(within(table).getByText(/номер даст портал/)).toBeInTheDocument();
    const drawing = screen.getByRole("heading", { name: "Чертёж DXF" }).closest("section")!;
    expect(within(drawing).getByText("АР_Стены")).toBeInTheDocument();
    expect(within(drawing).getByText(/Слои части «Электрика»/)).toBeInTheDocument();
    expect(within(drawing).queryByText(/Слои части «Потолки»/)).toBeNull();
    expect(within(drawing).getByText("ЭО_017 Розетка мест 2 - Кухня")).toBeInTheDocument();
  });
});
