"""Engineering takeoff of the master Pascal project: summed on the server by trade."""

from __future__ import annotations

from pathlib import Path

from karkas_ai.services import furnish_takeoff
from tests.test_furnish_photos import GUEST_TOKEN

REPO = Path(__file__).resolve().parents[1]
GUEST = {"Authorization": f"Bearer {GUEST_TOKEN}"}

# Placed nodes as Pascal keeps them (two pipe runs, a fitting, a trap, a duct,
# a register, two sockets, a sofa).
SCENE = {
    "rootNodeIds": [],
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
