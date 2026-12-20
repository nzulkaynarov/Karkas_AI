"""Cameras for photos of the master Pascal project, derived from the scene itself."""

from __future__ import annotations

import math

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
