"""What the ИИ-ГИП is told about the rooms of the 3D model (services/room_layout.py)."""

from __future__ import annotations

import copy
import math
from pathlib import Path

import pytest

from karkas_ai.config import Settings
from karkas_ai.services import ai_desk, pascal_scene
from karkas_ai.services.room_layout import layout_text
from tests.test_furnish_photos import MASTER

REPO = Path(__file__).resolve().parents[1]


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


def test_a_silent_editor_does_not_stop_the_instruction(monkeypatch: pytest.MonkeyPatch) -> None:
    def down(upstream: str, project: str) -> dict:
        raise pascal_scene.PascalSceneError("Редактор 3D-модели не отвечает.") from None

    monkeypatch.setattr(pascal_scene, "fetch_scene", down)
    assert "модель сейчас не читается" in ai_desk._model_layout(Settings(repo_root=REPO))
    monkeypatch.setattr(pascal_scene, "fetch_scene", lambda upstream, project: _scene())
    assert "Кровать" in ai_desk._model_layout(Settings(repo_root=REPO))
