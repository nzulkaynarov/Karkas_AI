"""Engineering takeoff of a furnishing variant: summed on the server by trade."""

from __future__ import annotations

import shutil
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import furnish_takeoff, furnishing_service
from tests.test_furnish_photos import GUEST_TOKEN, TOKENS

REPO = Path(__file__).resolve().parents[1]
GUEST = {"Authorization": f"Bearer {GUEST_TOKEN}"}

# As the editor saves it: an overlay of placed nodes (two pipe runs, a fitting, a trap, a duct,
# a register, two sockets, a sofa).
SCENE = {
    "format": "karkas-furnish-overlay/1",
    "rootNodeIds": [],
    "anchors": {},
    "nodes": {
        "p1": {
            "id": "p1",
            "type": "pipe-segment",
            "path": [[0, 0, 0], [3, 0, 0], [3, 0, 4]],
            "diameter": 2,
            "pipeMaterial": "pvc",
            "system": "waste",
        },
        "p2": {
            "id": "p2",
            "type": "pipe-segment",
            "path": [[0, 0, 0], [0, 0, 1.5]],
            "diameter": 2,
            "pipeMaterial": "pvc",
            "system": "waste",
        },
        "f1": {
            "id": "f1",
            "type": "pipe-fitting",
            "diameter": 2,
            "angle": 90,
            "pipeMaterial": "pvc",
        },
        "t1": {"id": "t1", "type": "pipe-trap", "diameter": 1.5},
        "d1": {
            "id": "d1",
            "type": "duct-segment",
            "path": [[0, 2.5, 0], [0, 2.5, 2]],
            "shape": "round",
            "diameter": 6,
            "ductMaterial": "flex",
            "system": "supply",
        },
        "r1": {
            "id": "r1",
            "type": "duct-terminal",
            "terminalType": "diffuser",
            "width": 0.3,
            "depth": 0.15,
        },
        "s1": {
            "id": "s1",
            "type": "item",
            "asset": {"id": "power-outlet-moa09g0o", "name": "Power Outlet"},
        },
        "s2": {"id": "s2", "type": "item", "asset": {"id": "power-outlet-moa09g0o"}},
        "sofa": {"id": "sofa", "type": "item", "asset": {"id": "sofa", "name": "Sofa"}},
    },
}


def _rows(scene: dict) -> dict[tuple[str, str, str], object]:
    rows = furnish_takeoff.compute_takeoff(REPO, scene)["rows"]
    return {(r["trade"], r["name"], r["spec"]): r["quantity"] for r in rows}


def test_runs_are_measured_along_their_path_and_devices_counted() -> None:
    rows = _rows(SCENE)
    assert rows[("sanitary", "Канализационная труба", "ПВХ, Ø 2″ (51 мм)")] == 8.5
    assert rows[("sanitary", "Фасонная часть трубы", "ПВХ, Ø 2″ (51 мм), 90°")] == 1
    assert rows[("sanitary", "Сифон", "Ø 1,5″ (38 мм)")] == 1
    assert rows[("climate", "Воздуховод", "приток, гибкий, Ø 6″ (152 мм)")] == 2.0
    assert rows[("climate", "Диффузор", "300 × 150 мм")] == 1
    # catalog devices by trade, with their Russian names
    assert rows[("electrical", "Розетка", "")] == 2
    assert rows[("furniture", "Диван", "")] == 1


def test_takeoff_api_and_draft_workbook(tmp_path: Path) -> None:
    shutil.copytree(REPO / furnish_takeoff.CATALOG_DIR, tmp_path / furnish_takeoff.CATALOG_DIR)
    wip = tmp_path / "02_WORK_IN_PROGRESS"
    furnishing_service.save_variant(
        wip, tmp_path / "01_BASE_GEOMETRY", "main", name="Основной", scene=SCENE, saved_by="ГИП"
    )
    with TestClient(create_app(Settings(repo_root=tmp_path, auth_tokens=TOKENS))) as client:
        res = client.get("/api/furnishing/main/takeoff", headers=GUEST)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["variant"] == "Основной"
        assert any(a.startswith("[ASSUMPTION]") for a in body["assumptions"])
        assert client.get("/api/furnishing/none/takeoff", headers=GUEST).status_code == 404

        xlsx = client.get("/api/furnishing/main/takeoff.xlsx", headers=GUEST)
        assert xlsx.status_code == 200
    ws = load_workbook(BytesIO(xlsx.content)).active
    assert ws["A1"].value == "ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА"
    values = [c.value for row in ws.iter_rows() for c in row if c.value is not None]
    assert "Канализационная труба" in values and 8.5 in values
    assert any(isinstance(v, str) and v.startswith("[ASSUMPTION]") for v in values)
