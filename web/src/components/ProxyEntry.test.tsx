import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ProxyEntrySheet } from "@/components/ProxyEntry";
import type { TaskDetail } from "@/types/api";

const task = {
  id: 7,
  title: "Кухня и шкафы: раскрой и цена",
  assignee: { key: "member:4", label: "Цех «Мебель-Мастер»" },
  inputs: [],
  inputs_confirmed_at: null,
} as unknown as TaskDetail;

describe("ProxyEntrySheet", () => {
  afterEach(() => vi.restoreAllMocks());

  it("enters the workshop's result only with its file and its confirmation, marked how it came", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(task)));
    const done = vi.fn();
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ProxyEntrySheet task={task} open onClose={() => undefined} onDone={done} />
      </QueryClientProvider>,
    );
    expect(screen.getByText("Цех «Мебель-Мастер» не работает в портале")).toBeInTheDocument();
    const enter = screen.getByRole("button", { name: "Внести от имени участника" });
    expect(enter).toBeDisabled();

    const file = new File(["0\nSECTION"], "Кухня_раскрой_v2.dxf");
    fireEvent.change(screen.getByLabelText("Файлы от участника"), { target: { files: [file] } });
    expect(enter).toBeDisabled(); // not confirmed as final yet
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.change(screen.getByLabelText("Как получено"), { target: { value: "telegram" } });
    fireEvent.click(enter);

    await waitFor(() => expect(done).toHaveBeenCalled());
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("/api/tasks/7/proxy");
    const form = init?.body as FormData;
    expect(form.get("kind")).toBe("result");
    expect(form.get("received_via")).toBe("telegram");
    expect(form.get("final_confirmed")).toBe("true");
    expect(form.get("made_by")).toBe("Цех «Мебель-Мастер»");
    expect((form.get("files") as File).name).toBe("Кухня_раскрой_v2.dxf");
  });
});
