import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ModelFilePanel } from "@/components/ModelFile";
import { api } from "@/lib/api";
import type { ModelExportView } from "@/types/api";

const NONE: ModelExportView = { state: "none", project_version: 22, version: null, built_at: null, size_bytes: null, error: "" };

function show(view: ModelExportView) {
  vi.spyOn(api, "modelExport").mockResolvedValue(view);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ModelFilePanel />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("ModelFilePanel", () => {
  afterEach(() => vi.restoreAllMocks());

  it("builds the file and says it is being built", async () => {
    vi.spyOn(api, "buildModelExport").mockResolvedValue({ ...NONE, state: "building", version: 22 });
    show(NONE);
    fireEvent.click(await screen.findByRole("button", { name: "Собрать" }));
    expect(await screen.findByText("Собирается из версии 22. Страницу можно закрыть")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByRole("link", { name: /FreeCAD/ })).toHaveAttribute("href", "/source?tab=measurements");
  });

  it("gives the ready file", async () => {
    show({ ...NONE, state: "ready", version: 22, built_at: "2026-12-20T09:20:00Z", size_bytes: 6_300_000 });
    expect(await screen.findByRole("link", { name: "Скачать" })).toHaveAttribute("href", "/api/pascal/export/model.glb");
    expect(screen.getByText(/^Версия 22, собран .*, 6\.01 МБ$/)).toBeInTheDocument();
  });

  it("does not pass an older file for the current one, and says why it failed", async () => {
    show({ ...NONE, state: "outdated", version: 22, project_version: 23 });
    expect(await screen.findByText("Собран из версии 22, а сейчас 23")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Собрать заново" })).toBeInTheDocument();
    show({ ...NONE, state: "failed", error: "сервер занят" });
    expect(await screen.findByText("Не собрался: сервер занят. Попробуйте позже")).toBeInTheDocument();
  });
});
