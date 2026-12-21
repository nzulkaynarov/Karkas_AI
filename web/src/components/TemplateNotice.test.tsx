import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TemplateNotice } from "@/components/TemplateNotice";
import { api } from "@/lib/api";
import { formatDay } from "@/lib/utils";

function show() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <TemplateNotice />
    </QueryClientProvider>,
  );
}

const REFUSED = {
  missing: false,
  reason: "В файле ошибка около строки 212: пропущена запятая.",
  file: "templates/objects/private_house.json",
  changed_at: new Date(2025, 11, 21, 16, 40).toISOString(),
  good_since: new Date(2025, 11, 21, 14, 5).toISOString(),
};

describe("TemplateNotice (plan К2)", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows nothing while the template reads", async () => {
    const get = vi.spyOn(api, "getTemplateStatus").mockResolvedValue({ refused: null });
    show();
    await vi.waitFor(() => expect(get).toHaveBeenCalled());
    expect(screen.queryByText(/шаблона объекта/)).toBeNull();
  });

  it("says why, by which version the portal works, and has no button to hide it", async () => {
    vi.spyOn(api, "getTemplateStatus").mockResolvedValue({ refused: REFUSED });
    show();
    expect(await screen.findByText("Правка шаблона объекта не принята")).toBeInTheDocument();
    const text = screen.getByRole("status").textContent ?? "";
    expect(text).toContain("В файле ошибка около строки 212: пропущена запятая.");
    expect(text).toContain(
      `Портал работает по прежней версии шаблона, сохранённой ${formatDay(REFUSED.good_since, true)}.`,
    );
    expect(text).toContain("Исправьте файл — полоса уйдёт сама.");
    expect(text).toContain(
      `templates/objects/private_house.json · изменён ${formatDay(REFUSED.changed_at, true)}`,
    );
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("tells a file that is gone apart, and a portal with no earlier version", async () => {
    vi.spyOn(api, "getTemplateStatus").mockResolvedValue({
      refused: { ...REFUSED, missing: true, reason: "Файл удалён или переименован.", good_since: null },
    });
    show();
    expect(await screen.findByText("Файл шаблона объекта не найден")).toBeInTheDocument();
    const text = screen.getByRole("status").textContent ?? "";
    expect(text).toContain("Прежней исправной версии нет: страницы объекта не открываются");
    expect(text).toContain("Верните файл на место.");
    expect(text).toContain(`· замечено ${formatDay(REFUSED.changed_at, true)}`);
  });
});
