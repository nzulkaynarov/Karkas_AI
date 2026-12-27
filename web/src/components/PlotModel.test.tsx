import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PlotModel } from "@/components/PlotModel";
import type { PlotScene } from "@/types/api";

vi.mock("@google/model-viewer", () => ({}));

const show = (scene: PlotScene) => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(scene), { headers: { "Content-Type": "application/json" } })),
  );
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <PlotModel />
    </QueryClientProvider>,
  );
};

afterEach(() => vi.unstubAllGlobals());

describe("«Модель» → «3D»", () => {
  it("turns to a building by its button and back to the whole plot", async () => {
    const { container } = show({
      model_url: "/api/geometry/files/preview.glb?v=1",
      built_at: "2026-12-27T09:30:52+00:00",
      targets: [{ name: "Старый дом", box: [13000, 0, 0, 26000, 10000, 5000] }],
      around: [],
    });
    const house = await screen.findByRole("button", { name: "Старый дом" });
    const viewer = () => container.querySelector("model-viewer");
    expect(viewer()?.getAttribute("camera-target")).toBe("auto auto auto");
    fireEvent.click(house);
    expect(house.getAttribute("aria-pressed")).toBe("true");
    expect(viewer()?.getAttribute("camera-target")).toBe("19.50m 2.50m -5.00m");
    fireEvent.click(screen.getByRole("button", { name: "Весь участок" }));
    expect(viewer()?.getAttribute("camera-target")).toBe("auto auto auto");
  });

  it("says when the model did not open", async () => {
    const { container } = show({ model_url: "/x.glb", built_at: "", targets: [], around: [] });
    await vi.waitFor(() => expect(container.querySelector("model-viewer")).not.toBeNull());
    fireEvent(container.querySelector("model-viewer") as Element, new Event("error"));
    expect(await screen.findByText("Модель не открылась")).toBeTruthy();
  });

  it("says when there is no model yet", async () => {
    show({ model_url: null, built_at: "", targets: [], around: [] });
    expect(await screen.findByText(/Модели участка ещё нет/)).toBeTruthy();
  });
});
