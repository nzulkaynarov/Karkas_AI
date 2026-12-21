import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AtComputer } from "@/components/AtComputer";

function asPhone(phone: boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockImplementation((query: string) => ({
      matches: phone && query.includes("max-width"),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  );
}

function renderBlock() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/gates/concept?v=2"]}>
        <AtComputer what="Отправка пакета" why="Отправка замораживает версию пакета." />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("AtComputer (plan Ш3)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("shows nothing at a computer", () => {
    asPhone(false);
    const { container } = renderBlock();
    expect(container).toBeEmptyDOMElement();
  });

  it("on a phone says why and sends the link of this page to oneself", async () => {
    asPhone(true);
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify({ items: [], unread: 1 })));
    renderBlock();
    expect(screen.getByText("Отправка пакета — за компьютером")).toBeInTheDocument();
    expect(screen.getByText("Отправка замораживает версию пакета.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Отправить ссылку себе" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Ссылка отправлена" })).toBeDisabled());
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("/api/notifications/self");
    expect(JSON.parse(String(init?.body))).toEqual({
      link: "/gates/concept?v=2",
      title: "Отправка пакета",
    });
  });

  it("copies the full address of this page", async () => {
    asPhone(true);
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderBlock();
    fireEvent.click(screen.getByRole("button", { name: "Скопировать ссылку" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Ссылка скопирована" })).toBeInTheDocument(),
    );
    expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/gates/concept?v=2`);
  });
});
