"""Integration tests for Cycle 2 v0.2 ecosystem services and FastAPI endpoints."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services.job_queue import JobQueueManager

REPO_ROOT = Path(__file__).resolve().parent.parent


def _seed_isolated_repo(tmp_path: Path) -> Path:
    """Create a lightweight isolated repo copy with real eh_table, facts, BOM, and PDFs."""
    for rel in (
        "00_MASTER_CONTEXT/inputs_measurements/facts",
        "00_MASTER_CONTEXT/equipment_datasheets",
        "01_BASE_GEOMETRY",
        "02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/scripts/freecad",
        "02_WORK_IN_PROGRESS/D02_Electrical_Automation",
        "02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing",
        "02_WORK_IN_PROGRESS/D04_Custom_Fabrication",
        "02_WORK_IN_PROGRESS/D05_Visuals_Landscape/renders",
        "03_DELIVERABLES/PKG_01_Electrical",
        "03_DELIVERABLES/PKG_02_MEP_HVAC",
        "03_DELIVERABLES/PKG_03_Fabrication",
        "04_BUDGET_AND_PROCUREMENT",
        "99_ARCHIVE/PKG_01_Electrical",
    ):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)

    shutil.copy2(
        REPO_ROOT / "00_MASTER_CONTEXT/project_passport.md",
        tmp_path / "00_MASTER_CONTEXT/project_passport.md",
    )
    shutil.copy2(
        REPO_ROOT / "00_MASTER_CONTEXT/inputs_measurements/facts/sample_roomplan_kitchen_pom8.json",
        tmp_path / "00_MASTER_CONTEXT/inputs_measurements/facts/sample_roomplan_kitchen_pom8.json",
    )
    shutil.copy2(
        REPO_ROOT / "00_MASTER_CONTEXT/inputs_measurements/facts/brief.md",
        tmp_path / "00_MASTER_CONTEXT/inputs_measurements/facts/brief.md",
    )

    dh_src = REPO_ROOT / "02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine"
    dh_dst = tmp_path / "02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine"
    shutil.copy2(
        dh_src / "scripts/freecad/eh_table.csv",
        dh_dst / "scripts/freecad/eh_table.csv",
    )

    d02_src = REPO_ROOT / "02_WORK_IN_PROGRESS/D02_Electrical_Automation"
    d02_dst = tmp_path / "02_WORK_IN_PROGRESS/D02_Electrical_Automation"
    for name in (
        "eh_section_1200.json",
        "electrical_summary.json",
        "vru_boiler_ups.wireviz.yml",
        "vru_boiler_ups.wireviz.svg",
        "vru_boiler_ups.wireviz.bom.tsv",
    ):
        src = d02_src / name
        if src.is_file():
            shutil.copy2(src, d02_dst / name)

    pkg01_src = REPO_ROOT / "03_DELIVERABLES/PKG_01_Electrical"
    pkg01_dst = tmp_path / "03_DELIVERABLES/PKG_01_Electrical"
    for f in pkg01_src.iterdir():
        if f.is_file():
            shutil.copy2(f, pkg01_dst / f.name)

    d03_src = REPO_ROOT / "02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing"
    if (d03_src / "mep_summary.json").is_file():
        shutil.copy2(
            d03_src / "mep_summary.json",
            tmp_path / "02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing/mep_summary.json",
        )
    pkg02_src = REPO_ROOT / "03_DELIVERABLES/PKG_02_MEP_HVAC"
    if pkg02_src.is_dir():
        for f in pkg02_src.iterdir():
            if f.is_file():
                shutil.copy2(f, tmp_path / "03_DELIVERABLES/PKG_02_MEP_HVAC" / f.name)

    d04_src = REPO_ROOT / "02_WORK_IN_PROGRESS/D04_Custom_Fabrication"
    if (d04_src / "fabrication_summary.json").is_file():
        shutil.copy2(
            d04_src / "fabrication_summary.json",
            tmp_path / "02_WORK_IN_PROGRESS/D04_Custom_Fabrication/fabrication_summary.json",
        )
    pkg03_src = REPO_ROOT / "03_DELIVERABLES/PKG_03_Fabrication"
    if pkg03_src.is_dir():
        for f in pkg03_src.iterdir():
            if f.is_file():
                shutil.copy2(f, tmp_path / "03_DELIVERABLES/PKG_03_Fabrication" / f.name)

    budget_src = REPO_ROOT / "04_BUDGET_AND_PROCUREMENT"
    if budget_src.is_dir():
        for name in ("budget_summary.json", "Master_Budget_KRK001.xlsx"):
            src = budget_src / name
            if src.is_file():
                shutil.copy2(src, tmp_path / "04_BUDGET_AND_PROCUREMENT" / name)

    d05_src = REPO_ROOT / "02_WORK_IN_PROGRESS/D05_Visuals_Landscape"
    if (d05_src / "visuals_manifest.json").is_file():
        shutil.copy2(
            d05_src / "visuals_manifest.json",
            tmp_path / "02_WORK_IN_PROGRESS/D05_Visuals_Landscape/visuals_manifest.json",
        )
        renders_src = d05_src / "renders"
        if renders_src.is_dir():
            for png in renders_src.glob("*.png"):
                shutil.copy2(
                    png,
                    tmp_path / "02_WORK_IN_PROGRESS/D05_Visuals_Landscape/renders" / png.name,
                )

    arch_src = REPO_ROOT / "99_ARCHIVE/PKG_01_Electrical"
    if arch_src.is_dir():
        for batch in arch_src.iterdir():
            if batch.is_dir():
                dst_batch = tmp_path / "99_ARCHIVE/PKG_01_Electrical" / batch.name
                dst_batch.mkdir(parents=True, exist_ok=True)
                for f in batch.iterdir():
                    if f.is_file():
                        shutil.copy2(f, dst_batch / f.name)
    return tmp_path


def _make_client(repo_root: Path) -> TestClient:
    cfg = Settings(
        repo_root=repo_root,
        docling_serve_url="http://127.0.0.1:9",
        ollama_base_url="http://127.0.0.1:9",
        auth_disabled=True,
    )
    return TestClient(create_app(cfg))


def test_health_wireviz_bom_and_revision_diff(tmp_path: Path) -> None:
    repo = _seed_isolated_repo(tmp_path)
    client = _make_client(repo)

    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["wireviz_available"] is True
    assert "ai_provider" in health

    wv = client.get("/api/wireviz").json()
    assert len(wv) == 1
    assert wv[0]["stem"] == "vru_boiler_ups.wireviz"
    svg_resp = client.get(wv[0]["svg_url"])
    assert svg_resp.status_code == 200
    assert "<svg" in svg_resp.text

    bom = client.get("/api/packages/PKG_01_Electrical/bom-preview").json()
    assert len(bom["sheets"]) >= 1
    assert bom["sheets"][0]["row_count"] > 5

    diff = client.get("/api/packages/PKG_01_Electrical/revisions-diff").json()
    meta_path = repo / "03_DELIVERABLES" / "PKG_01_Electrical" / "package_meta.json"
    expected_version = json.loads(meta_path.read_text(encoding="utf-8"))["current_version"]
    assert diff["current_version"] == expected_version
    assert len(diff["files"]) >= 1
    assert "pdf2takeoff" in diff["pdf2takeoff_cli_hint"]

    bom_mep = client.get("/api/packages/PKG_02_MEP_HVAC/bom-preview").json()
    assert len(bom_mep["sheets"]) == 3
    assert bom_mep["sheets"][0]["row_count"] >= 15

    bom_fab = client.get("/api/packages/PKG_03_Fabrication/bom-preview").json()
    assert len(bom_fab["sheets"]) == 3
    assert bom_fab["sheets"][0]["row_count"] >= 10

    budget = client.get("/api/budget").json()
    assert budget["packages_total"] == 4
    assert budget["grand_total_usd"] > budget["subtotal_usd"] > 0
    assert client.get("/api/budget/xlsx").status_code == 200

    visuals = client.get("/api/visuals").json()
    assert len(visuals) == 3
    first_img = client.get(visuals[0]["image_url"])
    assert first_img.status_code == 200
    assert first_img.headers["content-type"].startswith("image/png")


def test_roomplan_demo_match_and_apply_updates_eh_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _seed_isolated_repo(tmp_path)
    # Stub heavy checks/rebuilds so unit test runs deterministically in <1s
    monkeypatch.setattr(
        "karkas_ai.services.eh_table_service.run_dh_pipeline",
        lambda mode="check", **kw: {"check_params": 1},
    )
    monkeypatch.setattr(
        "karkas_ai.routes.workspace.refresh_eh_derived_artifacts",
        lambda **kw: {"packages_rebuilt": ["PKG_04", "PKG_01"]},
    )

    client = _make_client(repo)
    demo = client.post("/api/lidar/demo")
    assert demo.status_code == 200
    report = demo.json()
    assert report["room_num"] == 8
    assert report["walls_count"] == 4
    assert any(m["matched_mark"] == "О8" and m["after_width_mm"] == 1360 for m in report["matches"])
    assert "±20 мм" in report["poka_yoke_notice"]
    # A second demo replaces the first instead of adding another scan file.
    again = client.post("/api/lidar/demo").json()
    assert again["scan_id"] == report["scan_id"] == "lidar-00000000"
    scans = repo / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "lidar_scans"
    assert len(list(scans.glob("lidar-00000000*.json"))) == 1

    # Base Geometry Lock: applying without explicit confirmation is refused.
    refused = client.post(
        f"/api/lidar/scans/{report['scan_id']}/apply",
        json={"selected_elements": ["О8"]},
    )
    assert refused.status_code == 428

    apply_resp = client.post(
        f"/api/lidar/scans/{report['scan_id']}/apply",
        json={"selected_elements": ["О8"], "confirm_base_geometry": True},
    )
    assert apply_resp.status_code == 200
    job = apply_resp.json()
    assert job["id"].startswith("job-")

    csv_text = (
        repo / "02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/scripts/freecad/eh_table.csv"
    ).read_text(encoding="utf-8")
    assert "1360" in csv_text
    assert "iPhone LiDAR RoomPlan" in csv_text


def test_ai_chat_proposals_voice_rfc_and_datasheets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _seed_isolated_repo(tmp_path)
    monkeypatch.setattr(
        "karkas_ai.services.eh_table_service.run_dh_pipeline",
        lambda mode="check", **kw: {"check_params": 1},
    )
    monkeypatch.setattr(
        "karkas_ai.services.ai_assistant.refresh_eh_derived_artifacts",
        lambda **kw: {"packages_rebuilt": ["PKG_01"]},
    )

    client = _make_client(repo)

    # Opening edit proposal
    chat_op = client.post("/api/ai/chat", json={"message": "Окно О8 кухни 1360×1420 низ 860"})
    assert chat_op.status_code == 200
    props = chat_op.json()["proposals"]
    assert len(props) == 1
    assert props[0]["action_type"] == "update_opening"
    assert "D02_Electrical_Automation" in props[0]["affected_domains"]

    # The ИИ-ГИП does not change a size itself: it opens an issue with the proposal.
    table = (
        repo / "02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/scripts/freecad/eh_table.csv"
    )
    before = table.read_bytes()
    applied_op = client.post(f"/api/ai/proposals/{props[0]['proposal_id']}/apply")
    assert applied_op.status_code == 200, applied_op.text
    issue_id = applied_op.json()["issue_id"]
    assert applied_op.json()["job"] is None and table.read_bytes() == before
    issue = client.get(f"/api/issues/{issue_id}").json()
    assert issue["status"] == "proposed" and issue["ball"]["key"] == "role:gip"
    proposal = issue["proposals"][0]
    assert proposal["element_mark"] == "О8"
    assert {c["field"]: c["after"] for c in proposal["changes"]}["width_mm"] == 1360
    assert any("План дома для разделов" in line for line in proposal["impacts"])

    # Circuit override proposal
    chat_c = client.post("/api/ai/chat", json={"message": "Линия 2.03 мощность 3800 Вт"})
    assert chat_c.status_code == 200
    c_props = chat_c.json()["proposals"]
    assert len(c_props) == 1 and c_props[0]["action_type"] == "update_circuit"
    applied_c = client.post(f"/api/ai/proposals/{c_props[0]['proposal_id']}/apply")
    assert applied_c.status_code == 200
    ov_path = repo / "02_WORK_IN_PROGRESS/D02_Electrical_Automation/circuit_overrides.json"
    assert ov_path.is_file() and "3800" in ov_path.read_text(encoding="utf-8")

    # MEP boiler/BKN override proposal
    chat_m = client.post("/api/ai/chat", json={"message": "БКН котельной: измени объём на 200 л"})
    assert chat_m.status_code == 200
    m_props = chat_m.json()["proposals"]
    assert len(m_props) == 1 and m_props[0]["action_type"] == "update_mep"
    assert m_props[0]["red_zone"] is True
    applied_m = client.post(f"/api/ai/proposals/{m_props[0]['proposal_id']}/apply")
    assert applied_m.status_code == 200
    mep_ov = repo / "02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing/mep_overrides.json"
    assert mep_ov.is_file() and "200" in mep_ov.read_text(encoding="utf-8")

    # Fabrication kitchen override proposal
    chat_f = client.post("/api/ai/chat", json={"message": "Кухня пом. 8: длина гарнитура 3800 мм"})
    assert chat_f.status_code == 200
    f_props = chat_f.json()["proposals"]
    assert len(f_props) == 1 and f_props[0]["action_type"] == "update_fabrication"
    applied_f = client.post(f"/api/ai/proposals/{f_props[0]['proposal_id']}/apply")
    assert applied_f.status_code == 200
    fab_ov = repo / "02_WORK_IN_PROGRESS/D04_Custom_Fabrication/fabrication_overrides.json"
    assert fab_ov.is_file() and "3800" in fab_ov.read_text(encoding="utf-8")

    # Voice RFC webhook
    rfc = client.post(
        "/api/webhooks/field-voice-rfc",
        json={
            "transcript": "Проверить высоту вывода под вытяжку в кухне пом. 8",
            "red_zone": False,
        },
    )
    assert rfc.status_code == 200
    assert rfc.json()["title"].startswith("[Голос с объекта]")

    # Local datasheet search fallback
    ds = client.get("/api/datasheets/search?q=brief").json()
    assert ds["backend"] == "local"
    assert len(ds["results"]) >= 1


@pytest.mark.asyncio
async def test_job_queue_enforces_single_concurrency() -> None:
    queue = JobQueueManager(concurrency=1)
    active = 0
    peak = 0

    def slow_job(cb):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        cb(50, "working")
        time.sleep(0.08)
        active -= 1
        return {"ok": True}

    j1 = queue.enqueue("t1", "Task 1", slow_job)
    j2 = queue.enqueue("t2", "Task 2", slow_job)
    assert j1.id != j2.id

    import asyncio

    for _ in range(40):
        if queue.active_count() == 0:
            break
        await asyncio.sleep(0.03)

    assert peak == 1
    assert queue.get_job(j1.id).status == "succeeded"  # type: ignore[union-attr]
    assert queue.get_job(j2.id).status == "succeeded"  # type: ignore[union-attr]
