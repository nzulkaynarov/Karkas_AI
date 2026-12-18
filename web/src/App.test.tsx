import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { IntakePage } from "@/pages/IntakePage";
import { PackagesPage } from "@/pages/PackagesPage";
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
});
