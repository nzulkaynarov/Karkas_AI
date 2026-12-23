"""What the ИИ-ГИП is told about the rooms of the 3D model (services/room_layout.py)."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path

from karkas_ai.config import Settings
from karkas_ai.services import ai_desk, base_plan
from karkas_ai.services.room_layout import layout_text

REPO = Path(__file__).resolve().parents[1]

# A master scene as Pascal's scene API returns it: one level, a closed room, the lot.
MASTER = {
    "rootNodeIds": ["site"],
    "nodes": {
        "site": {
            "id": "site",
            "type": "site",
            "polygon": {"type": "polygon", "points": [[0, 0], [30, 0], [30, 20], [0, 20]]},
        },
        "lvl": {"id": "lvl", "type": "level", "height": 3.08},
        "plate": {
            "id": "plate",
            "type": "slab",
            "parentId": "lvl",
            "plateRole": "base",
            "elevation": 0.5,
        },
        **{
            f"w{i}": {"id": f"w{i}", "type": "wall", "parentId": "lvl", "start": a, "end": b}
            for i, (a, b) in enumerate(
                [([10, 5], [20, 5]), ([20, 5], [20, 12]), ([20, 12], [10, 12]), ([10, 12], [10, 5])]
            )
        },
        "z1": {
            "id": "z1",
            "type": "zone",
            "parentId": "lvl",
            "name": "Кухня",
            "polygon": [[10, 5], [20, 5], [20, 12], [10, 12]],
        },
    },
}


def _scene() -> dict:
    scene = copy.deepcopy(MASTER)
    nodes = scene["nodes"]
    for i in range(4):
        nodes[f"w{i}"]["thickness"] = 0.4
    nodes["d"] = {
        "type": "door",
        "parentId": "w0",
        "position": [2.0, 1, 0],
        "width": 0.9,
        "height": 2.1,
    }
    nodes["bed"] = {
        "type": "item",
        "parentId": "lvl",
        "name": "Кровать",
        "position": [12.0, 0, 7.0],
        "rotation": [0, math.pi / 2, 0],
        "asset": {"dimensions": [0.9, 0.5, 2.0]},
    }
    nodes["ceiling"] = {"type": "ceiling", "parentId": "lvl"}
    nodes["lamp"] = {
        "type": "item",
        "parentId": "ceiling",
        "name": "Светильник",
        "position": [15.0, 0, 8.5],
        "asset": {"dimensions": [0.4, 0.1, 0.4]},
    }
    # a point in the middle of a side does not make a room «not rectangular»
    nodes["z1"]["polygon"].insert(1, [15, 5])
    return scene


def test_a_room_is_told_by_clear_size_openings_and_pieces(tmp_path: Path) -> None:
    text = layout_text(tmp_path, _scene())
    assert "### Кухня: 9600 (запад–восток) × 6600 (север–юг)\n" in text
    assert "- дверь 900×2100, стена: север, середина на 1800 вдоль стены" in text
    assert "- Кровать, 900×2000×500, место 1800; 1800, повёрнут на 90°" in text
    assert "- Светильник, 400×400×100, место 4800; 3300, на потолке" in text


def test_the_ai_gip_gets_the_rooms_from_the_plan_of_the_house(tmp_path: Path) -> None:
    assert "план дома сейчас не читается" in ai_desk._model_layout(Settings(repo_root=tmp_path))
    plan = {
        "ceiling": 2700,
        "rooms": [{"number": 1, "name": "Кухня", "rect": [420, 420, 2900, 5800], "area_m2": 13.34}],
        "walls": [
            {
                "axis": "y",
                "rect": [0, 0, 420, 6000],
                "openings": [
                    {
                        "kind": "window",
                        "rect": [0, 1000, 420, 2200],
                        "width": 1200,
                        "sill": 900,
                        "height": 1400,
                    }
                ],
            }
        ],
    }
    path = tmp_path / base_plan.PLAN
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(plan), encoding="utf-8")
    text = ai_desk._model_layout(Settings(repo_root=tmp_path))
    assert "- Кухня: 2480 × 5380 мм (запад–восток × север–юг), 13,34 м², потолок 2700 мм" in text
    assert "  - окно 1200 × 1400 мм, низ на 900 мм от пола" in text
