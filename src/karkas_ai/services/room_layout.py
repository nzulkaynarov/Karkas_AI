"""The rooms of the 3D model as text: what the ИИ-ГИП needs to judge a layout.

Per room: its clear size, doors and windows, and every piece standing or hanging in it, in
millimetres from the room's north-west corner. Calculated from the scene Pascal stores; the
passport and the room list alone name areas, not places.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from karkas_ai.services.furnish_takeoff import CATALOG_DIR
from karkas_ai.services.pascal_house import inside

HOW_TO_READ = (
    "Размеры в мм. Место — от внутреннего северо-западного угла комнаты: первое число на восток, "
    "второе на юг, до середины предмета или проёма. Размер предмета — ширина × глубина × высота."
)
#: An opening belongs to every room whose outline passes this close to it.
ON_WALL_M = 0.3


def _mm(value: float) -> int:
    return round(value * 1000)


def _sides(polygon: list[list[float]]) -> list[tuple[list[float], list[float]]]:
    return list(zip(polygon, polygon[1:] + polygon[:1], strict=True))


def _wall_beside(walls: list[dict[str, Any]], axis: int, at: float, lo: float, hi: float) -> float:
    """Half the thickness of the wall along this side of a room (the outline runs on its axis)."""
    other = 1 - axis
    halves = [
        float(w.get("thickness") or 0) / 2
        for w in walls
        if abs(w["start"][axis] - at) < 0.05
        and abs(w["end"][axis] - at) < 0.05
        and min(w["start"][other], w["end"][other]) < hi - 0.05
        and max(w["start"][other], w["end"][other]) > lo + 0.05
    ]
    return max(halves, default=0.0)


def _to_outline(p: tuple[float, float], polygon: list[list[float]]) -> float:
    best = math.inf
    for a, b in _sides(polygon):
        dx, dz = b[0] - a[0], b[1] - a[1]
        length = dx * dx + dz * dz or 1.0
        t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dz) / length))
        best = min(best, math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dz))
    return best


def clear_rect(
    zone: dict[str, Any], walls: list[dict[str, Any]]
) -> tuple[float, float, float, float]:
    """West, east, north and south faces of the walls round a room (its largest extent)."""
    polygon = zone["polygon"]
    xs, zs = [p[0] for p in polygon], [p[1] for p in polygon]
    x0, x1, z0, z1 = min(xs), max(xs), min(zs), max(zs)
    return (
        x0 + _wall_beside(walls, 0, x0, z0, z1),
        x1 - _wall_beside(walls, 0, x1, z0, z1),
        z0 + _wall_beside(walls, 1, z0, x0, x1),
        z1 - _wall_beside(walls, 1, z1, x0, x1),
    )


def layout_text(repo_root: Path, scene: dict[str, Any]) -> str:
    """Every room of the scene with its size, openings and pieces; empty without rooms."""
    try:
        names = json.loads((repo_root / CATALOG_DIR / "item-names-ru.json").read_text("utf-8"))
    except (OSError, ValueError):
        names = {}
    nodes: dict[str, dict[str, Any]] = scene["nodes"]
    walls = [n for n in nodes.values() if n.get("type") == "wall"]
    openings = []
    for n in nodes.values():
        wall = nodes.get(n.get("parentId") or "", {})
        if n.get("type") not in {"door", "window"} or wall.get("type") != "wall":
            continue
        (x0, z0), (x1, z1) = wall["start"], wall["end"]
        length = math.dist((x0, z0), (x1, z1)) or 1.0
        t = float(n["position"][0]) / length
        openings.append((n, (x0 + (x1 - x0) * t, z0 + (z1 - z0) * t)))
    rooms = []
    for zone in nodes.values():
        polygon = zone.get("polygon") or []
        if zone.get("type") != "zone" or not zone.get("name") or len(polygon) < 3:
            continue
        xs, zs = [p[0] for p in polygon], [p[1] for p in polygon]
        x0, x1, z0, z1 = min(xs), max(xs), min(zs), max(zs)
        west, east, north, south = clear_rect(zone, walls)
        area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in _sides(polygon))) / 2
        whole = area > 0.99 * (x1 - x0) * (z1 - z0)
        note = "" if whole else " (комната не прямоугольная: наибольшие размеры)"
        lines = [
            f"### {zone['name']}: {_mm(east - west)} (запад–восток) × "
            f"{_mm(south - north)} (север–юг){note}"
        ]
        for n, (x, z) in openings:
            if _to_outline((x, z), polygon) > ON_WALL_M:
                continue
            kind = "дверь" if n["type"] == "door" else "окно"
            sides = {"запад": x - x0, "восток": x1 - x, "север": z - z0, "юг": z1 - z}
            side = min(sides, key=lambda k: abs(sides[k]))
            along = _mm(z - north) if side in {"запад", "восток"} else _mm(x - west)
            lines.append(
                f"- {kind} {_mm(n['width'])}×{_mm(n['height'])}, стена: {side}, "
                f"середина на {along} вдоль стены"
            )
        for n in nodes.values():
            pos = n.get("position")
            if n.get("type") != "item" or not pos or not inside((pos[0], pos[2]), polygon):
                continue
            asset = n.get("asset") or {}
            size = asset.get("dimensions") or [0, 0, 0]
            scale = n.get("scale") or [1, 1, 1]
            turn = round(math.degrees(float((n.get("rotation") or [0, 0, 0])[1]))) % 360
            name = names.get(str(asset.get("id") or ""), n.get("name") or "предмет")
            dims = "×".join(str(_mm(size[i] * scale[i])) for i in (0, 2, 1))
            hung = nodes.get(n.get("parentId") or "", {}).get("type") == "ceiling"
            lines.append(
                f"- {name}, {dims}, место {_mm(pos[0] - west)}; {_mm(pos[2] - north)}"
                + (f", повёрнут на {turn}°" if turn else "")
                + (", на потолке" if hung else "")
            )
        rooms.append("\n".join(lines))
    return f"{HOW_TO_READ}\n\n" + "\n\n".join(rooms) if rooms else ""
