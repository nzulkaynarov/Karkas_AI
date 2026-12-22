"""Electrics from the 3D model: the draft avoids openings, the numbers follow the model."""

from __future__ import annotations

import copy
import math
from typing import Any

import pytest

from karkas_ai.services import electrical, electrical_sheets, object_library
from karkas_ai.services.object_library import ObjectLibraryError, Piece


def _wall(a: list[float], b: list[float]) -> dict[str, Any]:
    return {"type": "wall", "start": a, "end": b, "thickness": 0.4, "parentId": "lvl"}


def _scene() -> dict[str, Any]:
    """A bedroom 4.6 × 3.6 m clear, a window in the west wall, a door in the south one."""
    nodes: dict[str, dict[str, Any]] = {
        "lvl": {"type": "level"},
        "n": _wall([0, 0], [5, 0]),
        "e": _wall([5, 0], [5, 4]),
        "s": _wall([5, 4], [0, 4]),
        "w": _wall([0, 4], [0, 0]),
        "z": {
            "type": "zone",
            "name": "Мастер-спальня",
            "parentId": "lvl",
            "ceilingHeight": 2.7,
            "polygon": [[0, 0], [5, 0], [5, 4], [0, 4]],
        },
        # the window: 1.0 m wide, sill at 0.5 m, its middle 2.0 m from the north axis
        "win": {
            "type": "window",
            "parentId": "w",
            "position": [2.0, 1.25, 0],
            "width": 1.0,
            "height": 1.5,
        },
        "door": {
            "type": "door",
            "parentId": "s",
            "position": [1.0, 1.05, 0],
            "width": 0.9,
            "height": 2.1,
        },
        "ceil": {"type": "ceiling", "parentId": "lvl"},
        "lamp": {
            "type": "item",
            "parentId": "ceil",
            "name": "Лампа",
            "position": [2.5, 0, 2.0],
            "asset": {"category": "light", "dimensions": [0.4, 0.1, 0.4]},
        },
        # a bedside with its back to the west wall, right at the window
        "bedside": {
            "type": "item",
            "parentId": "lvl",
            "name": "Прикроватная тумба",
            "position": [0.41, 0, 2.0],
            "rotation": [0, math.pi / 2, 0],
            "asset": {"dimensions": [0.45, 0.5, 0.4]},
        },
    }
    return {"nodes": {i: {"id": i, **n} for i, n in nodes.items()}}


class FakePascal:
    """Keeps what is placed the way the editor stores it."""

    def __init__(self, scene: dict[str, Any]) -> None:
        self.scene = scene

    def call(self, name: str, args: dict[str, Any]) -> Any:
        nodes = self.scene["nodes"]
        if name == "get_scene":
            return copy.deepcopy(self.scene)
        if name == "add_object":
            i = f"item_{len(nodes)}"
            nodes[i] = {
                "id": i,
                "type": "item",
                "name": args["name"],
                "parentId": args["parentId"],
                "position": args["position"],
                "side": args.get("side"),
                "asset": {"category": args["category"], "dimensions": [0.1, 0.1, 0.1]},
            }
            return {"nodeId": i}
        if name == "apply_patch":
            for p in args["patches"]:
                nodes[p["id"]].update(p["data"])
        return {}


def test_the_draft_keeps_off_the_window_and_the_door_and_reads_back_as_placed() -> None:
    scene = _scene()
    new, missed = electrical.draft(scene)
    assert missed == []
    socket = next(p for p in new if p.key == "socket_2")
    assert socket.side == "запад" and socket.group == "bedrooms"
    # Wanted at 1800 mm, where the window is (1300…2300 mm from the corner): stands beside it.
    assert not 1300 - 170 < socket.along < 2300 + 170
    switch = next(p for p in new if p.kind == "switch")
    assert switch.side == "юг" and switch.note == "Свет: Мастер-спальня"
    assert not 3350 < switch.along < 4250  # the doorway

    pascal = FakePascal(scene)
    assert electrical.place(pascal, "x", new) == len(new)  # type: ignore[arg-type]
    back = [p for p in electrical.points(scene) if p.kind != "light"]
    assert {(p.key, p.side, p.along, p.height, p.group) for p in back} == {
        (p.key, p.side, p.along, p.height, p.group) for p in new
    }


def test_moving_a_socket_in_the_model_changes_the_sheets_by_itself() -> None:
    scene = _scene()
    new, _ = electrical.draft(scene)
    electrical.place(FakePascal(scene), "x", new)  # type: ignore[arg-type]
    before = next(p for p in electrical.points(scene) if p.key == "socket_2")
    node = scene["nodes"][before.node_id]
    node["position"] = [node["position"][0] - 0.3, 0.9, 0.0]  # the west wall runs south to north
    after = next(p for p in electrical.points(scene) if p.key == "socket_2")
    assert after.along == before.along + 300 and after.height == 900
    text = electrical_sheets.sheets_html(scene, "Дом", 7)
    assert f"западная стена, {after.along} от северного угла" in text
    assert "ЧЕРНОВИК" in text and "проверяет инженер-электрик" in text
    names = {name for name, _, _ in electrical.materials(scene)}
    assert {"Розетка, мест 2", "Светильник потолочный"} <= names


def test_the_sheets_name_what_a_person_should_look_at() -> None:
    scene = _scene()
    assert "Мастер-спальня: у света нет выключателя." in electrical.remarks(scene)
    new, _ = electrical.draft(scene)
    electrical.place(FakePascal(scene), "x", new)  # type: ignore[arg-type]
    notes = electrical.remarks(scene)
    # 16.4 m of walls ask for five places by the usual rule; the draft put one by the bedside
    assert notes == [
        "Мастер-спальня: мест с розетками 1, по правилу «одна на каждые 4 м периметра» нужно 5."
    ]
    text = electrical_sheets.sheets_html(scene, "Дом", 7)
    assert "Что проверить" in text and notes[0] in text and "Ввод: три фазы" in text
    # a door to the street with the switch far from it is named too
    scene["nodes"]["door2"] = {
        "id": "door2",
        "type": "door",
        "parentId": "n",
        "position": [4.0, 1.05, 0],
        "width": 0.9,
        "height": 2.1,
    }
    assert "Мастер-спальня: у двери с улицы нет выключателя." in electrical.remarks(scene)


def test_one_protective_device_per_phase_and_a_box_for_every_flush_device(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scene = _scene()
    new, _ = electrical.draft(scene)
    electrical.place(FakePascal(scene), "x", new)  # type: ignore[arg-type]
    bought = {name: n for name, _, n in electrical.materials(scene)}
    lines = electrical.groups(scene)
    assert {g.phase for g in lines} == {"L1", "L2"}  # light and sockets on different phases
    assert bought["УЗО 2P 40А 30мА"] == 2 and bought["Подрозетник Ø68"] == 3
    one = {**electrical.rules(), "input": {"phases": 1}}
    monkeypatch.setattr(electrical, "rules", lambda: one)
    assert {g.phase for g in electrical.groups(scene)} == {"L1"}
    assert dict((n, q) for n, _, q in electrical.materials(scene))["УЗО 2P 40А 30мА"] == 1


def test_a_copied_device_without_the_portals_mark_is_still_counted() -> None:
    """The editor's «duplicate» may drop our metadata: the device is known by its name."""
    scene = _scene()
    scene["nodes"]["copy"] = {
        "id": "copy",
        "type": "item",
        "name": "Розетка, мест 1",
        "parentId": "n",
        "position": [3.0, 0.3, 0],
        "side": "front",
        "asset": {"category": "electrical", "dimensions": [0.08, 0.08, 0.01]},
    }
    point = next(p for p in electrical.points(scene) if p.node_id == "copy")
    assert (point.room, point.side, point.along) == ("Мастер-спальня", "север", 2800)
    assert point.group == "bedrooms"


def test_a_piece_that_would_stand_in_the_wall_is_refused_before_anything_is_placed() -> None:
    scene = _scene()
    _, position, _ = object_library.spot(scene, Piece("Мастер-спальня", "bed_1600", 1035, 1800, 90))
    assert position == [1.235, 0.0, 2.0]
    with pytest.raises(ObjectLibraryError, match="заходит в стену на 100 мм"):
        object_library.spot(scene, Piece("Мастер-спальня", "bed_1600", 925, 1800, 90))
    with pytest.raises(ObjectLibraryError, match="Нет такой комнаты"):
        object_library.spot(scene, Piece("Чердак", "chair", 500, 500))


def test_every_library_entry_and_rule_names_what_exists() -> None:
    items = object_library.library()
    for key, item in items.items():
        assert (object_library.LIBRARY_DIR / f"{item['module']}.js").is_file(), key
    r = electrical.rules()
    used = [x for rows in r["by_piece"].values() for x in rows] + r["fixed"]
    assert {x["key"] for x in used} <= set(items) and set(r["by_piece"]) <= set(items)
    assert {x["group"] for x in used if "group" in x} <= set(r["groups"])
    assert set(r["room_group"].values()) <= set(r["groups"])
    rooms = set(r["room_group"])
    checks = r["checks"]
    assert set(checks["perimeter_rooms"]) | set(checks["kitchens"]) <= rooms
    assert {x["room"] for x in checks["expected"]} <= rooms
