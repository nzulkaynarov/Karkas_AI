import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RestartNotice } from "@/components/RestartNotice";
import { api } from "@/lib/api";

function show() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <RestartNotice />
    </QueryClientProvider>,
  );
}

describe("RestartNotice (plan К10)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    sessionStorage.clear();
  });

  it("shows nothing while no restart is announced", async () => {
    const get = vi.spyOn(api, "getRestart").mockResolvedValue({ at: null });
    show();
    await vi.waitFor(() => expect(get).toHaveBeenCalled());
    expect(screen.queryByText(/перезапустится/)).toBeNull();
  });

  it("names the time and hides after «Понятно» for this announcement", async () => {
    const at = new Date(2026, 11, 21, 18, 30).toISOString();
    vi.spyOn(api, "getRestart").mockResolvedValue({ at });
    const { unmount } = show();
    expect(await screen.findByText("Портал перезапустится в 18:30, на полминуты")).toBeInTheDocument();
    expect(screen.getByText("Сохраните то, что вводите: страница перезагрузится.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Понятно" }));
    expect(screen.queryByText(/перезапустится/)).toBeNull();
    unmount();
    show();
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText(/перезапустится/)).toBeNull();
  });
});
