import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { IntakePage } from "@/pages/IntakePage";
import { PackagesPage } from "@/pages/PackagesPage";
import { StatusPage } from "@/pages/StatusPage";
import { WorkspacePage } from "@/pages/WorkspacePage";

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
          headline: "АКТУАЛЬНАЯ ВЕРСИЯ — МОЖНО РАБОТАТЬ",
          message: "Пакет утверждён.",
          current_approved_version: "v1.0",
          current_draft_version: null,
          signoff: {
            pkg: "PKG_01_Electrical",
            version: "v1.0",
            approver_name: "Умарбек",
            approver_role: "ГИП",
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
      expect(screen.getByText("АКТУАЛЬНАЯ ВЕРСИЯ — МОЖНО РАБОТАТЬ")).toBeInTheDocument();
    });
    expect(screen.getByText(/Умарбек/)).toBeInTheDocument();
  });

  it("enforces Poka-Yoke confirmation checkbox before approving a package", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify([
          {
            pkg: "PKG_01_Electrical",
            title: "Электрика и автоматизация",
            recommended_first: true,
            traffic_light: "amber",
            status_label: "ЧЕРНОВИК (v1.0)",
            current_version: "v1.0",
            approved_version: null,
            draft_version: "v1.0",
            mandatory_slots: [
              { slot: "01_TZ_and_RFQ", label: "ТЗ", present: true, matched_files: ["01_TZ_and_RFQ_v1.0.pdf"] },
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
            qr_status_url: "http://192.168.88.241:8090/status/PKG_01_Electrical/v1.0",
            qr_data_uri: null,
          },
        ]),
        { status: 200 },
      ),
    );

    renderWithQuery(<PackagesPage />);

    await waitFor(() => {
      expect(screen.getByText("Утвердить (Sign-Off)")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Утвердить (Sign-Off)"));
    const confirmBtn = screen.getByText("Да, утвердить версию").closest("button");
    expect(confirmBtn).toBeDisabled();

    fireEvent.change(screen.getByPlaceholderText("Например: Умарбек"), {
      target: { value: "Умарбек" },
    });
    expect(confirmBtn).toBeDisabled();

    const checkbox = screen.getByRole("checkbox");
    fireEvent.click(checkbox);
    expect(confirmBtn).not.toBeDisabled();
  });

  it("displays TBD badge and CAD import action on IntakePage", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/api/passport")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              object_name: "[TBD]",
              project_code: "KRK-001",
              owner_name: "Умарбек",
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
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/intake/files")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([
              {
                category: "inputs_measurements",
                name: "full_house.ifc",
                size_bytes: 20480,
                modified_at: "2026-12-18T11:00:00Z",
                extension: ".ifc",
                download_url: "/api/intake/download/inputs_measurements/full_house.ifc",
                cad_importable: true,
              },
            ]),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            imported: false,
            locked: false,
            report: null,
            views_urls: {},
            preview_glb_url: null,
          }),
          { status: 200 },
        ),
      );
    });

    renderWithQuery(<IntakePage />);

    await waitFor(() => {
      expect(screen.getByText(/Не заполнено полей: 2/)).toBeInTheDocument();
    });
    expect(screen.getByText("full_house.ifc")).toBeInTheDocument();
    expect(screen.getByText("В базу 3D")).toBeInTheDocument();
  });

  it("renders WorkspacePage 4-step pipeline and applies AI Copilot diff proposal", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/api/ai/status")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              provider: "local_ollama",
              model: "ollama_chat/qwen3:8b",
              litellm_base_url: "http://127.0.0.1:4000",
              ollama_base_url: "http://127.0.0.1:11434",
              langfuse_enabled: false,
              concurrency_limit: 1,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/ai/chat") && init?.method === "POST") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              reply: "Подготовлена карточка правки окна О8.",
              provider: "local_ollama",
              model: "ollama_chat/qwen3:8b",
              llm_used: false,
              proposals: [
                {
                  proposal_id: "prop-test1",
                  action_type: "update_opening",
                  title: "Обновить проём О8",
                  summary_ru: "Запись в eh_table.csv",
                  affected_domains: ["D01_Architecture_Layout", "D02_Electrical_Automation"],
                  red_zone: false,
                  diffs: [
                    { field: "ширина, мм", target: "О8", before: "1400", after: "1360" },
                  ],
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
              message: "eh_table.csv обновлён.",
              diffs: [],
              job: null,
              rfc: null,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/budget")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              object_name: "KRK-001",
              generated_at: "2026-12-19T00:00:00Z",
              contingency_pct: 15,
              packages_complete: 4,
              packages_total: 4,
              subtotal_phase1_usd: 34251.75,
              subtotal_phase2_usd: 3183.0,
              subtotal_usd: 37434.75,
              reserve_phase1_usd: 5137.76,
              reserve_phase2_usd: 477.45,
              reserve_usd: 5615.21,
              grand_total_phase1_usd: 39389.51,
              grand_total_phase2_usd: 3660.45,
              grand_total_usd: 43049.96,
              pkg04_excluded_openings_usd: 6130.0,
              xlsx_file: "Master_Budget_KRK001.xlsx",
              packages: [
                {
                  pkg: "PKG_03_Fabrication",
                  title: "Кухня и проёмы",
                  version: "v1.0",
                  completeness_pct: 100,
                  status_label: "ЧЕРНОВИК (v1.0)",
                  phase1_usd: 12085.05,
                  phase2_usd: 310.0,
                  total_usd: 12395.05,
                  risk_note: "",
                },
              ],
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/packages")) {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      if (url.includes("/api/datasheets/search")) {
        return Promise.resolve(
          new Response(JSON.stringify({ query: "", backend: "local", results: [] }), {
            status: 200,
          }),
        );
      }
      if (url.includes("/api/geometry/eh-section")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              bounds_mm: [0, 0, 13000, 10300],
              wall_polys: [],
              openings: [],
              rooms: [],
              opening_records: [],
              status_summary: { sketchup: 10, замер: 2 },
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/passport")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              object_name: "Дом мечты в Янгибазаре",
              project_code: "KRK-001",
              owner_name: "Умарбек",
              site_manager: "",
              location: "Ташкент",
              standards: "",
              structural_constraints: "",
              utility_limits: "",
              budget_cap: "",
              reserve_pct: "",
              target_packages: "",
              tbd_fields: [],
              raw_markdown: "",
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    renderWithQuery(<WorkspacePage />);

    await waitFor(() => {
      expect(screen.getByText("Паспорт и Очереди")).toBeInTheDocument();
      expect(screen.getByText(/43,049\.96/)).toBeInTheDocument();
    });
    const promptBtns = screen.getAllByText("Окно О8 кухни 1360×1420 низ 860");
    fireEvent.click(promptBtns[0]);

    await waitFor(() => {
      expect(screen.getByText("Обновить проём О8")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByText("Применить и обновить"));

    // Opening edits rewrite base geometry: Base Geometry Lock dialog must be confirmed first.
    const confirmBtn = await screen.findByRole("button", { name: /Подтвердить и пересобрать/ });
    expect(confirmBtn).toBeDisabled();
    fireEvent.click(screen.getByLabelText(/подтверждаю изменение базовой геометрии/));
    expect(confirmBtn).toBeEnabled();
    fireEvent.click(confirmBtn);

    await waitFor(() => {
      const applyCall = vi
        .mocked(globalThis.fetch)
        .mock.calls.find(([u]) => String(u).includes("/api/ai/proposals/prop-test1/apply"));
      expect(applyCall?.[1]?.body).toBe(JSON.stringify({ confirm_base_geometry: true }));
    });
    await waitFor(() => {
      expect(screen.getByText("Применено")).toBeInTheDocument();
    });
  });

  it("loads LiDAR RoomPlan puzzle report on Step 2 with ±20 mm warning", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/api/lidar/demo")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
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
              poka_yoke_notice: "LiDAR iPhone (±20 мм): нужен контрольный замер рулеткой для PKG_03.",
              created_at: "2026-12-19T00:00:00Z",
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/geometry/eh-section")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              bounds_mm: [0, 0, 13000, 10300],
              wall_polys: [],
              openings: [],
              rooms: [],
              opening_records: [],
              status_summary: { sketchup: 10 },
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/ai/status")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              provider: "local_ollama",
              model: "ollama_chat/qwen3:8b",
              litellm_base_url: "http://127.0.0.1:4000",
              ollama_base_url: "http://127.0.0.1:11434",
              langfuse_enabled: false,
              concurrency_limit: 1,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/passport")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              object_name: "KRK-001",
              project_code: "KRK-001",
              owner_name: "Умарбек",
              site_manager: "",
              location: "Янгибазар",
              standards: "",
              structural_constraints: "",
              utility_limits: "",
              budget_cap: "",
              reserve_pct: "",
              target_packages: "",
              tbd_fields: [],
              raw_markdown: "",
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/datasheets/search")) {
        return Promise.resolve(
          new Response(JSON.stringify({ query: "", backend: "local", results: [] }), {
            status: 200,
          }),
        );
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    renderWithQuery(<WorkspacePage />);
    fireEvent.click(screen.getByText("Обмер LiDAR и 2D/3D"));
    await waitFor(() => {
      expect(screen.getByText("Демо-скан Кухни (пом. 8)")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByText("Демо-скан Кухни (пом. 8)"));
    await waitFor(() => {
      expect(screen.getByText(/±20 мм/)).toBeInTheDocument();
      expect(screen.getByText("1360 × 1420 / 860")).toBeInTheDocument();
    });
  });
});
