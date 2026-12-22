"""Cameras for photos of the master Pascal project, derived from the scene itself."""

from __future__ import annotations

import math
from typing import Any

from karkas_ai.services import pascal_scene
from tests.test_furnish_photos import MASTER


def _forward(quaternion: list[float]) -> list[float]:
    """Where a three.js camera with this rotation looks (its local -Z)."""
    x, y, z, w = quaternion
    return [-(2 * (x * z + w * y)), -(2 * (y * z - w * x)), -(1 - 2 * (x * x + y * y))]


def test_views_look_at_the_house_and_into_each_room() -> None:
    views = {v["id"]: v for v in pascal_scene.photo_views(MASTER)}
    assert set(views) == {"aerial-sw", "aerial-ne", "street-s", "room-z1"}

    street = views["street-s"]["camera"]
    assert street["position"][1] == pascal_scene.EYE_HEIGHT_M
    assert street["position"][2] > 12  # south of the house (z grows to the south)
    assert _forward(street["quaternion"])[2] < 0  # looking north, at it

    room = views["room-z1"]["camera"]
    x, y, z = room["position"]
    assert 10 < x < 20 and 5 < z < 12  # inside the room
    assert math.isclose(y, 0.5 + pascal_scene.EYE_HEIGHT_M)  # on its raised floor
    f = _forward(room["quaternion"])
    assert f[0] * (15 - x) + f[2] * (8.5 - z) > 0  # looking across it
    assert room["resolution"] == pascal_scene.PHOTO_RESOLUTION


def test_no_walls_no_views() -> None:
    assert pascal_scene.photo_views({"nodes": {}}) == []


def test_a_room_is_photographed_from_the_room_not_from_a_wall_or_a_shower() -> None:
    """The outline runs along the wall axes: half a metre from a corner of thick walls is still
    inside one; a tall piece in the best corner sends the camera to another."""
    room = [[0.0, 0.0], [5.0, 0.0], [5.0, 4.0], [0.0, 4.0]]
    walls = {
        f"w{i}": {"type": "wall", "start": a, "end": b, "thickness": 0.9}
        for i, (a, b) in enumerate(zip(room, room[1:] + room[:1], strict=True))
    }
    zone = {"id": "z", "type": "zone", "name": "Ванная", "parentId": "l", "polygon": room}

    def eye(*items: dict[str, Any]) -> tuple[float, float]:
        nodes = {"l": {"type": "level"}, **walls, "z": zone}
        nodes |= {f"i{i}": {"type": "item", "parentId": "l", **n} for i, n in enumerate(items)}
        views = {v["id"]: v["camera"] for v in pascal_scene.photo_views({"nodes": nodes})}
        x, _, z = views["room-z"]["position"]
        assert 0.45 + pascal_scene.WALL_CLEAR_M <= x <= 5.0 - 0.45 - pascal_scene.WALL_CLEAR_M
        assert 0.45 + pascal_scene.WALL_CLEAR_M <= z <= 4.0 - 0.45 - pascal_scene.WALL_CLEAR_M
        return x, z

    x, z = eye()
    shower = {"asset": {"dimensions": [1, 2, 1]}, "position": [x, 0, z], "rotation": [0, 0, 0]}
    bed = {**shower, "asset": {"dimensions": [1, 0.6, 1]}}
    assert eye(bed) == (x, z)
    assert eye(shower) != (x, z)
