import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AiCopilotPanel } from "@/components/AiCopilotPanel";
import { PackagePage } from "@/pages/PackagePage";
import { SourcePage } from "@/pages/SourcePage";
import { StatusPage } from "@/pages/StatusPage";

function renderWithQuery(ui: React.ReactElement, initialRoute = "/") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialRoute]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Answers API calls by the first matching path fragment; unknown calls get an empty list. */
function mockApi(routes: [string, unknown][]) {
  return vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
    const url = typeof input === "string" ? input : input.toString();
    const hit = routes.find(([fragment]) => url.includes(fragment));
    return Promise.resolve(new Response(JSON.stringify(hit ? hit[1] : []), { status: 200 }));
  });
}

const PASSPORT = {
  object_name: "[TBD]",
  project_code: "KRK-001",
  owner_name: "ГИП",
  site_manager: "[TBD]",
  location: "Ташкент",
  standards: "ШНК",
  structural_constraints: "[TBD]",
  utility_limits: "[TBD]",
  budget_cap: "[TBD]",
  reserve_pct: "15%",
  target_packages: "PKG_01_Electrical",
  tbd_fields: ["object_name", "site_manager"],
  raw_markdown: "",
};

const EH_SECTION = {
  bounds_mm: [0, 0, 13000, 10300],
  wall_polys: [],
  openings: [],
  rooms: [{ num: 8, name: "Кухня", center: [0, 0], bounds: [0, 0, 1, 1], area_m2: 10 }],
  opening_records: [],
  status_summary: { sketchup: 10 },
};

describe("Karkas Desk UI", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders green QR status page with approver metadata", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          pkg: "PKG_01_Electrical",
          version: "v1.0",
          traffic_light: "green",
          headline: "Версия актуальна — можно работать",
          message: "Пакет подписан снаружи.",
          current_approved_version: "v1.0",
          current_draft_version: null,
          signoff: {
            pkg: "PKG_01_Electrical",
            version: "v1.0",
            approver_name: "Заказчик: Фарида Рахимова",
            approver_role: "подпись снаружи",
            comment: "OK",
            approved_at: "2026-12-18T11:00:00Z",
          },
          latest_pdf_url: "/api/packages/PKG_01_Electrical/files/02_Drawings_v1.0.pdf",
        }),
        { status: 200 },
      ),
    );

    renderWithQuery(
      <Routes>
        <Route path="/status/:pkg/:version" element={<StatusPage />} />
      </Routes>,
      "/status/PKG_01_Electrical/v1.0",
    );

    await waitFor(() => {
      expect(screen.getByText("Версия актуальна — можно работать")).toBeInTheDocument();
    });
    expect(screen.getByText(/Фарида Рахимова/)).toBeInTheDocument();
  });

  it("asks to confirm before admitting a package version for signing", async () => {
    mockApi([
      [
        "/api/packages",
        [
          {
            pkg: "PKG_01_Electrical",
            title: "Электрика",
            recommended_first: true,
            traffic_light: "amber",
            status_label: "Черновик (v1.0)",
            current_version: "v1.0",
            approved_version: null,
            draft_version: "v1.0",
            mandatory_slots: [
              { slot: "01_TZ_and_RFQ", label: "01 — ТЗ", present: true, matched_files: [] },
            ],
            completeness_pct: 100,
            files: [
              {
                name: "02_Drawings_v1.0.pdf",
                size_bytes: 1024,
                modified_at: "2026-12-18T11:00:00Z",
                extension: ".pdf",
                download_url: "/api/packages/PKG_01_Electrical/files/02_Drawings_v1.0.pdf",
              },
            ],
            archived_versions: [],
            latest_signoff: null,
            admitted_version: null,
            admitted_by: null,
            admitted_at: null,
            signed_version: null,
            signed_by: [],
            signed_at: null,
            qr_status_url: null,
            qr_data_uri: null,
          },
        ],
      ],
      ["/api/budget", { packages: [] }],
      ["/api/bom-preview", { pkg: "PKG_01_Electrical", file: "", sheets: [], error: null }],
    ]);

    renderWithQuery(
      <Routes>
        <Route path="/documents/:pkg" element={<PackagePage />} />
      </Routes>,
      "/documents/PKG_01_Electrical",
    );

    const admit = await screen.findByRole("button", { name: "Допустить версию v1.0 к подписи" });
    // Decision Р14: nobody in the firm approves; only an outside signature does.
    expect(screen.queryByRole("button", { name: /Утвердить/ })).not.toBeInTheDocument();
    fireEvent.click(admit);
    const confirmBtn = await screen.findByRole("button", { name: "Допустить" });
    expect(confirmBtn).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox"));
    expect(confirmBtn).toBeEnabled();
  });

  it("shows unfilled passport fields and offers an uploaded model as the house model", async () => {
    mockApi([
      ["/api/passport", PASSPORT],
      [
        "/api/intake/files",
        [
          {
            category: "inputs_measurements",
            name: "full_house.ifc",
            size_bytes: 20480,
            modified_at: "2026-12-18T11:00:00Z",
            extension: ".ifc",
            download_url: "/api/intake/download/inputs_measurements/full_house.ifc",
            cad_importable: true,
          },
        ],
      ],
      ["/api/geometry/eh-section", EH_SECTION],
      ["/api/geometry", { imported: false, locked: false, report: null, views_urls: {}, preview_glb_url: null }],
    ]);

    renderWithQuery(
      <Routes>
        <Route path="/source" element={<SourcePage />} />
      </Routes>,
      "/source",
    );
    expect(await screen.findByText("Не заполнено: 2")).toBeInTheDocument();

    fireEvent.mouseDown(screen.getByRole("tab", { name: /Обмеры/ }));
    expect(await screen.findByText("full_house.ifc")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Сделать моделью дома/ })).toBeInTheDocument();
  });

  it("compares an uploaded scan with the model and warns about its ±20 mm accuracy", async () => {
    mockApi([
      [
        "/api/lidar/demo",
        {
          scan_id: "lidar-demo1",
          filename: "sample_roomplan_kitchen_pom8.json",
          room_num: 8,
          walls_count: 4,
          walls: [],
          matches: [
            {
              scan_id: "w8",
              kind: "window",
              matched_record_id: "EH_E1_Wall_04_Opening_03",
              matched_mark: "О8",
              element_name: "EH_E1_Window_08",
              before_width_mm: 1400,
              after_width_mm: 1360,
              delta_width_mm: -40,
              before_height_mm: 1300,
              after_height_mm: 1420,
              delta_height_mm: 120,
              before_sill_mm: 900,
              after_sill_mm: 860,
              delta_sill_mm: -40,
              confidence: "high",
              warning: "",
            },
          ],
          usdz_saved_name: null,
          poka_yoke_notice: "Скан телефона ±20 мм: нужен контрольный замер рулеткой.",
          created_at: "2026-12-19T00:00:00Z",
        },
      ],
      ["/api/geometry/eh-section", EH_SECTION],
      ["/api/geometry", { imported: false, locked: false, report: null, views_urls: {}, preview_glb_url: null }],
    ]);

    renderWithQuery(
      <Routes>
        <Route path="/source" element={<SourcePage />} />
      </Routes>,
      "/source?tab=measurements",
    );
    fireEvent.click(await screen.findByRole("button", { name: "Показать пример скана" }));
    expect(await screen.findByText(/±20 мм/)).toBeInTheDocument();
    expect(screen.getByText("1360 × 1420 / 860")).toBeInTheDocument();
  });

  it("turns an AI size change into an issue instead of applying it", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/api/ai/chat") && init?.method === "POST") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              reply: "Подготовлена карточка правки окна О8.",
              provider: "gateway",
              model: "luna-smart",
              llm_used: false,
              proposals: [
                {
                  proposal_id: "prop-test1",
                  action_type: "update_opening",
                  title: "Замечание: изменить проём О8",
                  summary_ru: "ИИ-ГИП сам размер не меняет.",
                  affected_domains: ["D01_Architecture_Layout", "D02_Electrical_Automation"],
                  red_zone: false,
                  diffs: [{ field: "ширина, мм", target: "О8", before: "1400", after: "1360" }],
                  payload: {},
                  applied: false,
                },
              ],
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/ai/proposals/prop-test1/apply")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              proposal_id: "prop-test1",
              applied: true,
              message: "Создано замечание № 14: решение по проёму примет ГИП.",
              diffs: [],
              job: null,
              rfc: null,
              issue_id: 14,
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    renderWithQuery(<AiCopilotPanel />);
    fireEvent.change(screen.getByLabelText("Вопрос ИИ-ГИП"), {
      target: { value: "Окно О8 кухни 1360×1420 низ 860" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Отправить сообщение ИИ" }));
    await waitFor(() => {
      expect(screen.getByText("Замечание: изменить проём О8")).toBeInTheDocument();
    });
    // No base-geometry dialog here: nothing changes until the ГИП decides on the issue.
    fireEvent.click(screen.getByRole("button", { name: "Создать замечание" }));
    expect(await screen.findByText("Замечание создано")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Открыть замечание" })).toHaveAttribute("href", "/issues/14");
    expect(screen.queryByText("Применено")).not.toBeInTheDocument();
  });

  it("shows an edit the ИИ-ГИП kept, and the ГИП writes it in with one button", async () => {
    const calls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      calls.push(`${init?.method ?? "GET"} ${url}`);
      if (url.includes("/api/ai/chat")) {
        const lines = [
          { step: "Смотрю: таблица точек раздела" },
          {
            done: {
              reply: "Правка подготовлена.\n\n- **Кабель:** +6 м",
              provider: "gateway",
              model: "",
              proposals: [],
              llm_used: true,
              looked: ["таблицу точек «Электрика»"],
              returns: [
                {
                  number: 5,
                  section: "electrics",
                  title: "Электрика",
                  by: "ИИ-ГИП (черновик по просьбе: ГИП)",
                  parts: [
                    { key: "new", title: "Новые точки", lines: ["№ 159 Розетка, мест 2, Детская"] },
                    {
                      key: "money",
                      title: "Что изменится в закупке",
                      lines: ["Итого закупка раздела: +21,50 USD"],
                    },
                  ],
                },
              ],
              notes: [],
              seconds: 18,
            },
          },
        ];
        return Promise.resolve(
          new Response(lines.map((l) => JSON.stringify(l)).join("\n") + "\n", {
            status: 200,
            headers: { "content-type": "application/x-ndjson" },
          }),
        );
      }
      if (url.includes("/api/section/returns/5/apply")) {
        return Promise.resolve(
          new Response(JSON.stringify({ id: "job-1", status: "queued" }), { status: 200 }),
        );
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    renderWithQuery(<AiCopilotPanel />);
    fireEvent.change(screen.getByLabelText("Вопрос ИИ-ГИП"), {
      target: { value: "Добавь двойную розетку в детской" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Отправить сообщение ИИ" }));

    expect(await screen.findByText("Электрика: правка № 5")).toBeInTheDocument();
    expect(screen.getByText("Смотрел: таблицу точек «Электрика».")).toBeInTheDocument();
    expect(screen.getByText("Итого закупка раздела: +21,50 USD")).toBeInTheDocument();
    expect(screen.getByText("Ждёт решения ГИП")).toBeInTheDocument();
    expect(screen.getByText("Кабель:").tagName).toBe("STRONG");

    fireEvent.click(screen.getByRole("button", { name: "Внести и пересобрать" }));
    expect(await screen.findByText("Вносится")).toBeInTheDocument();
    expect(calls).toContain("POST /api/section/returns/5/apply");
  });

  it("takes a question said by voice, a pasted photo, and keeps the talk's files", async () => {
    const sent: { url: string; body: unknown }[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      sent.push({ url, body: init?.body });
      if (url.includes("/api/ai/heard")) {
        return Promise.resolve(new Response(JSON.stringify({ text: "Подойдёт на линию кухни?" }), { status: 200 }));
      }
      if (url.includes("/api/ai/status")) {
        return Promise.resolve(new Response(JSON.stringify({ https_port: 8443 }), { status: 200 }));
      }
      if (url.includes("/api/ai/chat")) {
        const done = {
          reply: "Не подходит.",
          provider: "gateway",
          model: "",
          proposals: [],
          llm_used: true,
          looked: ["расчёт линий «Электрика»"],
          returns: [],
          notes: [],
          kept: ["шильдик.png"],
        };
        return Promise.resolve(new Response(JSON.stringify(done), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    // a page with no microphone (a plain http address) is told where there is one
    const { unmount } = renderWithQuery(<AiCopilotPanel />);
    fireEvent.click(screen.getByRole("button", { name: "Сказать голосом" }));
    expect(await screen.findByRole("link", { name: /^https:\/\/localhost:8443/ })).toBeInTheDocument();
    expect(screen.getByText(/приложите запись скрепкой/)).toBeInTheDocument();
    unmount();

    // a page with one records, and what was heard lands in the question's field
    class Recorder {
      static isTypeSupported = (kind: string) => kind === "audio/mp4";
      state = "inactive";
      mimeType = "audio/mp4";
      ondataavailable: ((e: { data: Blob }) => void) | null = null;
      onstop: (() => void) | null = null;
      start() {
        this.state = "recording";
      }
      stop() {
        this.state = "inactive";
        this.ondataavailable?.({ data: new Blob(["speech"]) });
        this.onstop?.();
      }
    }
    vi.stubGlobal("MediaRecorder", Recorder);
    const stream = { getTracks: () => [{ stop: vi.fn() }] };
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn(() => Promise.resolve(stream)) },
    });
    renderWithQuery(<AiCopilotPanel />);
    fireEvent.click(screen.getByRole("button", { name: "Сказать голосом" }));
    fireEvent.click(await screen.findByRole("button", { name: "Закончить запись" }));
    await waitFor(() => expect(screen.getByLabelText("Вопрос ИИ-ГИП")).toHaveValue("Подойдёт на линию кухни?"));
    const heard = sent.find((call) => call.url.includes("/api/ai/heard"))?.body as FormData;
    expect((heard.get("audio") as File).name).toBe("запись.m4a");

    // a snapshot from the clipboard gets a name and goes with the question
    const photo = new File(["x"], "image.png", { type: "image/png" });
    fireEvent.paste(screen.getByLabelText("Вопрос ИИ-ГИП"), { clipboardData: { files: [photo] } });
    expect(await screen.findByText(/^снимок-\w+\.png$/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Отправить сообщение ИИ" }));
    expect(await screen.findByText("Не подходит.")).toBeInTheDocument();
    expect(screen.getByText(/В разговоре остаётся: шильдик\.png/)).toBeInTheDocument();
    const asked = sent.find((call) => call.url.includes("/api/ai/chat"))?.body as FormData;
    expect(String(asked.get("session_id"))).not.toBe("karkas-desk");
    expect((asked.get("files") as File).name).toMatch(/^снимок-/);
    Reflect.deleteProperty(navigator, "mediaDevices");
    vi.unstubAllGlobals();
  });
});
