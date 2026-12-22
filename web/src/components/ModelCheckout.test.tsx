import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ModelCheckoutPanel, changesWord } from "@/components/ModelCheckout";
import { api } from "@/lib/api";
import type { ModelCheckoutView } from "@/types/api";

const FREE: ModelCheckoutView = {
  project_version: 22,
  taken: false,
  mine: false,
  taken_by: null,
  taken_at: null,
  base_version: null,
  can_take: true,
  can_release: false,
  editor_version: "1.1.6",
  local_editor_url: "http://pascal.localhost:3311",
  import_url: null,
};
const MINE: ModelCheckoutView = {
  ...FREE,
  taken: true,
  mine: true,
  taken_by: "Камила Ахмедова",
  taken_at: new Date(2026, 11, 21, 14, 20).toISOString(),
  base_version: 22,
  can_take: false,
  can_release: true,
};

function show() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <ModelCheckoutPanel />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("ModelCheckoutPanel (plan К11)", () => {
  afterEach(() => vi.restoreAllMocks());

  it("counts changes in Russian", () => {
    expect([1, 2, 5, 11, 21, 23].map(changesWord)).toEqual([
      "1 изменение",
      "2 изменения",
      "5 изменений",
      "11 изменений",
      "21 изменение",
      "23 изменения",
    ]);
  });

  it("shows nothing to someone who may not take the project", async () => {
    const get = vi.spyOn(api, "modelCheckout").mockResolvedValue({ ...FREE, can_take: false });
    show();
    await vi.waitFor(() => expect(get).toHaveBeenCalled());
    expect(screen.queryByText("Правка у себя")).toBeNull();
  });

  it("takes the project and gives it as a file from the portal itself", async () => {
    vi.spyOn(api, "modelCheckout").mockResolvedValue(FREE);
    const take = vi
      .spyOn(api, "takeModel")
      .mockResolvedValue({ ...MINE, import_url: "http://pascal.localhost:3311/import?src=x" });
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    show();
    expect(await screen.findByText("Никто")).toBeInTheDocument();
    expect(screen.getByText(/той же версии, что на сервере \(1\.1\.6\)/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Взять на правку" }));
    await vi.waitFor(() => expect(take).toHaveBeenCalled());
    expect(await screen.findByText("Вы · с 14:20")).toBeInTheDocument();
    // The file works from any network; the editor is not opened by itself (it may not be there).
    expect(screen.getByRole("link", { name: "Скачать файл проекта" })).toHaveAttribute(
      "href",
      "/api/pascal/checkout/download",
    );
    expect(open).not.toHaveBeenCalled();
    expect(screen.getByRole("link", { name: /Открыть сразу в редакторе/ })).toHaveAttribute(
      "href",
      "http://pascal.localhost:3311/import?src=x",
    );
  });

  it("opens the project in the editor on this computer by a fresh link", async () => {
    vi.spyOn(api, "modelCheckout").mockResolvedValue(MINE);
    const link = vi
      .spyOn(api, "relinkModel")
      .mockResolvedValue({ ...MINE, import_url: "http://pascal.localhost:3311/import?src=y" });
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Открыть сразу в редакторе на этом компьютере" }));
    await vi.waitFor(() => expect(link).toHaveBeenCalled());
    expect(open).toHaveBeenCalledWith("http://pascal.localhost:3311/import?src=y", "_blank", "noopener");
  });

  it("compares the returned file and lets choose on a piece changed on both sides", async () => {
    vi.spyOn(api, "modelCheckout").mockResolvedValue(MINE);
    vi.spyOn(api, "compareModel").mockResolvedValue({
      base_version: 22,
      project_version: 23,
      portal_changed_since: true,
      furnish: [
        { node_id: "chair", label: "Предмет «Кресло»", detail: "передвинуто или изменено", conflict: true },
        { node_id: "sofa", label: "Предмет «Диван»", detail: "добавлено", conflict: false },
      ],
      finish: [],
      shell: [
        {
          node_id: "w8",
          label: "Окно в помещении «Гостиная»",
          detail: "ширина 1200 → 1400 мм",
          conflict: false,
        },
      ],
      skipped: [{ node_id: "w1", label: "Стена в помещении «Кухня»", detail: "свой цвет", conflict: false }],
    });
    const back = vi
      .spyOn(api, "returnModel")
      .mockResolvedValue({ version: 24, accepted: 2, issues: [13], lost: [], skipped: [], photos_queued: 1 });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Вернуть с правкой" }));
    const file = new File(["{}"], "scene_2026-12-21.json", { type: "application/json" });
    fireEvent.change(screen.getByLabelText("Файл проекта"), { target: { files: [file] } });
    expect(await screen.findByText("Проект менялся, пока был у вас")).toBeInTheDocument();
    const choice = screen.getByRole("group", { name: "Что оставить: Предмет «Кресло»" });
    fireEvent.click(within(choice).getByRole("button", { name: "Ваше" }));
    expect(screen.getByText("Станут замечаниями")).toBeInTheDocument();
    expect(screen.getByText("Размеры в модель не войдут")).toBeInTheDocument();
    expect(screen.getByText("Свой цвет не войдёт")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Вернуть" }));
    await vi.waitFor(() => expect(back).toHaveBeenCalledWith(file, ["chair"]));
    expect(await screen.findByText("Правка вернулась")).toBeInTheDocument();
  });
});
