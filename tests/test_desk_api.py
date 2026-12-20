"""API tests for Karkas Desk FastAPI backend over an isolated ISO 19650 workspace."""

from __future__ import annotations

import json
from pathlib import Path

import openpyxl
import pytest
from httpx import ASGITransport, AsyncClient
from weasyprint import HTML

from karkas_ai.app import create_app
from karkas_ai.config import Settings


def _init_iso_workspace(root: Path) -> Settings:
    for rel in (
        "00_MASTER_CONTEXT/inputs_measurements",
        "00_MASTER_CONTEXT/site_photos",
        "00_MASTER_CONTEXT/equipment_datasheets",
        "01_BASE_GEOMETRY",
        "02_WORK_IN_PROGRESS/D01_Architecture_Layout",
        "02_WORK_IN_PROGRESS/D02_Electrical_Automation",
        "02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing",
        "02_WORK_IN_PROGRESS/D04_Custom_Fabrication",
        "02_WORK_IN_PROGRESS/D05_Visuals_Landscape",
        "03_DELIVERABLES/PKG_01_Electrical",
        "03_DELIVERABLES/PKG_02_MEP_HVAC",
        "03_DELIVERABLES/PKG_03_Fabrication",
        "03_DELIVERABLES/PKG_04_General_Works",
        "04_BUDGET_AND_PROCUREMENT",
        "99_ARCHIVE",
    ):
        (root / rel).mkdir(parents=True, exist_ok=True)

    (root / "00_MASTER_CONTEXT" / "project_passport.md").write_text(
        """# Project Passport
- **Object Name:** [TBD]
- **Project Code:** [TBD]
- **Project Owner / Architect (ГИП):** [TBD]
- **Site Manager (PM / Прораб):** [TBD]
- **Location / Region:** [TBD]
- **Building & Engineering Standards:** [TBD]
- **Structural / Architectural Constraints:** [TBD]
- **Utility Limits:** [TBD]
- **Total Budget Cap:** [TBD]
- **Procurement / Contingency Reserve:** [TBD]
- **Target Packages in Scope:** [TBD]
""",
        encoding="utf-8",
    )
    return Settings(
        repo_root=root,
        status_base_url="http://192.168.88.241:8090/status",
        auth_disabled=True,
    )


@pytest.mark.asyncio
async def test_passport_intake_packages_signoff_qr_and_rfc_flow(tmp_path: Path) -> None:
    """Exercise full MVP v0.1 API lifecycle: Passport, Intake, Build, Approve, QR, RFC."""
    settings = _init_iso_workspace(tmp_path)
    app = create_app(settings)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Health & Passport update
        health = await client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        passport_get = await client.get("/api/passport")
        assert passport_get.status_code == 200
        assert "object_name" in passport_get.json()["tbd_fields"]

        passport_put = await client.put(
            "/api/passport",
            json={
                "object_name": "Каркасный дом Пилот-1",
                "project_code": "KRK-001",
                "owner_name": "Умарбек",
                "site_manager": "Алишер",
                "location": "Ташкент",
                "standards": "ШНК / ПУЭ",
                "structural_constraints": "ЛСТК / дерево 150мм",
                "utility_limits": "15 кВт 3 фазы",
                "budget_cap": "50000 USD",
                "reserve_pct": "15%",
                "target_packages": "PKG_01_Electrical, PKG_03_Fabrication",
            },
        )
        assert passport_put.status_code == 200
        assert passport_put.json()["tbd_fields"] == []
        assert "Каркасный дом Пилот-1" in (
            tmp_path / "00_MASTER_CONTEXT" / "project_passport.md"
        ).read_text(encoding="utf-8")

        # 2. Intake upload & download + path traversal guard
        up = await client.post(
            "/api/intake/upload",
            data={"category": "inputs_measurements"},
            files={
                "file": (
                    "house_model.ifc",
                    b"ISO-10303-21;ENDSEC;",
                    "application/octet-stream",
                )
            },
        )
        assert up.status_code == 200
        assert up.json()["cad_importable"] is True

        bad_up = await client.post(
            "/api/intake/upload",
            data={"category": "site_photos"},
            files={"file": ("bad.exe", b"MZ", "application/octet-stream")},
        )
        assert bad_up.status_code == 400

        dl = await client.get("/api/intake/download/inputs_measurements/house_model.ifc")
        assert dl.status_code == 200
        assert dl.content == b"ISO-10303-21;ENDSEC;"

        # 3. Packages: upload 4 files to PKG_01_Electrical, verify BOM, build draft, then approve
        pkg_dir = tmp_path / "03_DELIVERABLES" / "PKG_01_Electrical"
        for pdf_name in ("01_TZ_and_RFQ.pdf", "02_Drawings.pdf", "03_Schematics_Bindings.pdf"):
            HTML(string=f"<html><body><h1>{pdf_name}</h1></body></html>").write_pdf(
                str(pkg_dir / pdf_name)
            )

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["SKU", "Name", "Qty", "Price", "Total"])
        ws.append(["C16", "Breaker 16A", 4, 5, "=C2*D2"])
        ws.append(["", "Sum", "=SUM(C2:C2)", "", "=SUM(E2:E2)"])
        wb.save(pkg_dir / "04_BOM_Spec.xlsx")
        wb.close()

        bom_res = await client.post("/api/packages/PKG_01_Electrical/verify-bom")
        assert bom_res.status_code == 200
        assert bom_res.json()["ok"] is True
        assert bom_res.json()["sum_formula_count"] == 2

        build_res = await client.post(
            "/api/packages/PKG_01_Electrical/build",
            json={"version": "v1.0", "approved": False},
        )
        assert build_res.status_code == 200
        assert build_res.json()["traffic_light"] == "amber"
        assert build_res.json()["completeness_pct"] == 100

        # QR check on v1.0 draft -> amber
        qr_draft = await client.get("/api/status/PKG_01_Electrical/v1.0")
        assert qr_draft.status_code == 200
        assert qr_draft.json()["traffic_light"] == "amber"

        # Approve without confirmed=True must fail
        unconfirmed = await client.post(
            "/api/packages/PKG_01_Electrical/approve",
            json={
                "version": "v1.1",
                "approver_name": "Умарбек",
                "approver_role": "ГИП",
                "confirmed": False,
            },
        )
        assert unconfirmed.status_code == 400

        # Approve v1.1 with confirmed=True -> green + archives v1.0 + logs signoff
        approved = await client.post(
            "/api/packages/PKG_01_Electrical/approve",
            json={
                "version": "v1.1",
                "approver_name": "Умарбек",
                "approver_role": "ГИП",
                "comment": "Проверено, в работу",
                "confirmed": True,
            },
        )
        assert approved.status_code == 200
        assert approved.json()["traffic_light"] == "green"
        assert approved.json()["approved_version"] == "v1.1"
        # Exactly one archive batch: the stamped v1.0 release. Raw unstamped sources are
        # consumed by the first build and must not appear as a separate archived version.
        assert len(approved.json()["archived_versions"]) == 1
        batch = (
            tmp_path / "99_ARCHIVE" / "PKG_01_Electrical" / approved.json()["archived_versions"][0]
        )
        assert sorted(f.name for f in batch.glob("*.pdf")) == [
            "01_TZ_and_RFQ_v1.0.pdf",
            "02_Drawings_v1.0.pdf",
            "03_Schematics_Bindings_v1.0.pdf",
        ]

        # QR check: v1.0 must now be RED (obsolete), v1.1 must be GREEN
        qr_old = await client.get("/api/status/PKG_01_Electrical/v1.0")
        assert qr_old.json()["traffic_light"] == "red"
        qr_new = await client.get("/api/status/PKG_01_Electrical/v1.1")
        assert qr_new.json()["traffic_light"] == "green"
        assert qr_new.json()["signoff"]["approver_name"] == "Умарбек"

        qr_html = await client.get("/status/PKG_01_Electrical/v1.1")
        assert qr_html.status_code == 200

        # 4. RFC creation with photo attachment & status transition
        rfc_create = await client.post(
            "/api/rfcs",
            data={
                "title": "Перенос щита на 300 мм",
                "description": "Мешает стойка каркаса у входа",
                "origin_domain": "D02_Electrical_Automation",
                "affected_domains": json.dumps(
                    ["D01_Architecture_Layout", "D02_Electrical_Automation"]
                ),
                "author": "Электрик",
                "red_zone": "false",
            },
            files={"photo": ("site.png", b"\x89PNG\r\n\x1a\n", "image/png")},
        )
        assert rfc_create.status_code == 200
        rfc_data = rfc_create.json()
        assert rfc_data["id"] == "RFC-001"
        assert rfc_data["photo_url"] is not None

        rfc_patch = await client.patch(
            "/api/rfcs/RFC-001",
            json={"status": "approved"},
        )
        assert rfc_patch.status_code == 200
        # Finding П7: waiting for a decision is "proposed", never shown as approved.
        assert rfc_patch.json()["status"] == "proposed"
        listed = await client.get("/api/rfcs")
        assert [r["status"] for r in listed.json()] == ["proposed"]
