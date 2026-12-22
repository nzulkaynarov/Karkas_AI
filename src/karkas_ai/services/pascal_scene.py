"""The master Pascal project, read on the server: its scene, a GLB of it, views to photograph.

Pascal is the master of the layout (karkas-pascal.service, loopback). The portal reads it:
- `fetch_scene`: the scene graph from Pascal's own scene API;
- `export_glb`: a GLB made by the stock editor's own "Export GLB", in headless Chromium
  (web/scripts/pascal-export-glb.cjs) — the browser-only exporter, run on the server;
- `photo_views`: cameras for Blender photos, derived from the scene itself (its lot, its
  building, its rooms), so nothing about the house is written here.
"""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import httpx

#: Picture size of a photo (16:9 Full HD), and a person's eye height for street and room views.
PHOTO_RESOLUTION = {"w": 1920, "h": 1080}
EYE_HEIGHT_M = 1.6
#: Where a person can stand with a camera: clear of the wall face, and of a piece taller than
#: their chest (a shower, a wardrobe), which would fill the picture.
WALL_CLEAR_M = 0.15
TALL_PIECE_M = 1.2
PIECE_CLEAR_M = 0.6


class PascalSceneError(RuntimeError):
    """The Pascal project could not be read or exported."""


def fetch_scene(upstream: str, project: str) -> dict[str, Any]:
    """The project's scene graph ({nodes, rootNodeIds, ...}) as Pascal stores it."""
    return dict(fetch_record(upstream, project)["graph"])


def fetch_record(upstream: str, project: str) -> dict[str, Any]:
    """The stored project: its `version` (one more with every save) and its `graph`."""
    try:
        reply = httpx.get(f"{upstream}/api/scenes/{project}", timeout=30)
    except httpx.HTTPError as exc:
        raise PascalSceneError("Редактор 3D-модели не отвечает. Сообщите ГИП.") from exc
    if reply.status_code == 404:
        raise PascalSceneError(f"В редакторе 3D-модели нет проекта «{project}».")
    reply.raise_for_status()
    data = reply.json()
    graph = data.get("graph") if isinstance(data.get("graph"), dict) else data
    if not isinstance(graph.get("nodes"), dict):
        raise PascalSceneError("3D-модель проекта пуста.")
    return {"version": int(data.get("version") or 0), "graph": graph}


class PascalVersionConflict(PascalSceneError):
    """The project was saved since it was read: nothing was written."""


def save_scene(upstream: str, project: str, graph: dict[str, Any], expected_version: int) -> int:
    """Write the graph as the project's next version, only over `expected_version`."""
    try:
        reply = httpx.put(
            f"{upstream}/api/scenes/{project}",
            json={"graph": graph, "expectedVersion": expected_version},
            timeout=60,
        )
    except httpx.HTTPError as exc:
        raise PascalSceneError("Редактор 3D-модели не отвечает. Сообщите ГИП.") from exc
    if reply.status_code == 409:
        raise PascalVersionConflict("Проект в портале только что изменили: сверьте файл ещё раз.")
    if reply.status_code >= 400:
        raise PascalSceneError("Редактор 3D-модели не принял проект.")
    return int(reply.json()["version"])


def editor_version(upstream: str) -> str | None:
    """The version of the stock editor on the server: the local one must be the same."""
    try:
        return str(httpx.get(f"{upstream}/api/health", timeout=5).json().get("version") or "")
    except (httpx.HTTPError, ValueError):
        return None


def resolve_node(node_cmd: Path | None = None) -> Path | None:
    """The configured Node, else the one on PATH, else the newest under ~/.nvm."""
    if node_cmd is not None and str(node_cmd) not in ("", "."):
        return node_cmd if node_cmd.is_file() else None
    found = shutil.which("node")
    if found:
        return Path(found)
    nvm = Path.home() / ".nvm" / "versions" / "node"
    candidates = sorted(
        (p for p in nvm.glob("*/bin/node") if p.is_file()),
        key=lambda p: [
            int(x) if x.isdigit() else 0 for x in p.parent.parent.name.lstrip("v").split(".")
        ],
    )
    return candidates[-1] if candidates else None


def export_glb(
    repo_root: Path, upstream: str, project: str, *, node_cmd: Path | None, timeout_s: int
) -> bytes:
    """The project as the stock editor exports it (GLB), made in headless Chromium."""
    node = resolve_node(node_cmd)
    if node is None:
        raise PascalSceneError("Нет Node.js на сервере: укажите KARKAS_NODE_CMD.")
    script = repo_root / "web" / "scripts" / "pascal-export-glb.cjs"
    with tempfile.TemporaryDirectory(prefix="karkas_pascal_glb_") as tmp:
        out = Path(tmp) / "scene.glb"
        try:
            proc = subprocess.run(
                [str(node), str(script), upstream, project, str(out)],
                cwd=repo_root / "web",
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise PascalSceneError(f"Выгрузка 3D-модели дольше {timeout_s} с.") from exc
        if proc.returncode != 0 or not out.is_file():
            detail = (proc.stderr or proc.stdout).strip()[-400:]
            raise PascalSceneError(f"3D-модель не выгрузилась: {detail}")
        return out.read_bytes()


def _look_at(eye: list[float], target: list[float]) -> list[float]:
    """Rotation [x, y, z, w] of a camera at `eye` looking at `target`, Y up (three.js)."""
    z = [eye[i] - target[i] for i in range(3)]
    zl = math.hypot(*z) or 1.0
    z = [v / zl for v in z]
    x = [z[2], 0.0, -z[0]]  # up × z
    xl = math.hypot(*x)
    x = [v / xl for v in x] if xl else [1.0, 0.0, 0.0]
    y = [z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0]]
    m00, m10, m20 = x
    m01, m11, m21 = y
    m02, m12, m22 = z
    trace = m00 + m11 + m22
    if trace > 0:
        s = 0.5 / math.sqrt(trace + 1)
        return [(m21 - m12) * s, (m02 - m20) * s, (m10 - m01) * s, 0.25 / s]
    if m00 > m11 and m00 > m22:
        s = 2 * math.sqrt(1 + m00 - m11 - m22)
        return [0.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s]
    if m11 > m22:
        s = 2 * math.sqrt(1 + m11 - m00 - m22)
        return [(m01 + m10) / s, 0.25 * s, (m12 + m21) / s, (m02 - m20) / s]
    s = 2 * math.sqrt(1 + m22 - m00 - m11)
    return [(m02 + m20) / s, (m12 + m21) / s, 0.25 * s, (m10 - m01) / s]


def _camera(eye: list[float], target: list[float], fov: float) -> dict[str, Any]:
    return {
        "position": [round(v, 3) for v in eye],
        "quaternion": [round(v, 6) for v in _look_at(eye, target)],
        "fov": fov,
        "resolution": dict(PHOTO_RESOLUTION),
    }


def _bounds(points: list[list[float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    zs = [p[1] for p in points]
    return min(xs), min(zs), max(xs), max(zs)


def _to_segment(p: tuple[float, float], a: list[float], b: list[float]) -> float:
    dx, dz = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dz * dz
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dz) / length)) if length else 0.0
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dz)


def _in_wall(p: tuple[float, float], walls: list[dict[str, Any]]) -> bool:
    return any(
        _to_segment(p, w["start"], w["end"]) < float(w.get("thickness") or 0.1) / 2 + WALL_CLEAR_M
        for w in walls
    )


def _near_tall(p: tuple[float, float], items: list[dict[str, Any]]) -> bool:
    """Whether a tall piece standing on the floor is right by this point."""
    for item in items:
        size, pos = (item.get("asset") or {}).get("dimensions"), item.get("position")
        if not size or not pos or float(size[1]) < TALL_PIECE_M:
            continue
        turn = float((item.get("rotation") or [0, 0, 0])[1])
        dx, dz = p[0] - pos[0], p[1] - pos[2]
        along = abs(dx * math.cos(turn) - dz * math.sin(turn)) - size[0] / 2
        across = abs(dx * math.sin(turn) + dz * math.cos(turn)) - size[2] / 2
        if math.hypot(max(0.0, along), max(0.0, across)) < PIECE_CLEAR_M:
            return True
    return False


def _standpoint(
    polygon: list[list[float]], walls: list[dict[str, Any]], items: list[dict[str, Any]]
) -> tuple[float, float]:
    """Where to photograph a room from: a step in from the corner with the longest view, out of
    the walls (the outline runs along their axes) and not up against a tall piece."""
    cx = sum(p[0] for p in polygon) / len(polygon)
    cz = sum(p[1] for p in polygon) / len(polygon)
    spots: list[tuple[bool, float, tuple[float, float]]] = []
    for x, z in polygon:
        for step in range(6, 25):  # 0.3 to 1.2 m along each wall of the corner
            move = step * 0.05
            spot = (
                x + math.copysign(min(move, abs(cx - x)), cx - x),
                z + math.copysign(min(move, abs(cz - z)), cz - z),
            )
            if not _in_wall(spot, walls):
                spots.append(
                    (_near_tall(spot, items), -math.hypot(spot[0] - cx, spot[1] - cz), spot)
                )
                break
    return min(spots)[2] if spots else (cx, cz)


def photo_views(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """Cameras for photos of the scene: the plot from the air, the house from the street,
    and each room from inside. Pascal frame: metres, x east, z south, y up."""
    nodes: dict[str, Any] = graph["nodes"]
    levels = [n for n in nodes.values() if n.get("type") == "level"]
    walls = [n for n in nodes.values() if n.get("type") == "wall"]
    if not walls:
        return []
    ends = [w["start"] for w in walls] + [w["end"] for w in walls]
    bx0, bz0, bx1, bz1 = _bounds(ends)
    top = sum(float(lv.get("height") or 0) for lv in levels) or 3.0
    centre = [(bx0 + bx1) / 2, top / 2, (bz0 + bz1) / 2]
    site = next((n for n in nodes.values() if n.get("type") == "site"), None)
    points = ((site or {}).get("polygon") or {}).get("points") or ends
    sx0, sz0, sx1, sz1 = _bounds(points)
    span = max(sx1 - sx0, sz1 - sz0)

    views: list[dict[str, Any]] = []
    for view_id, label, dx, dz in (
        ("aerial-sw", "Участок с воздуха, с юго-запада", -1, 1),
        ("aerial-ne", "Участок с воздуха, с северо-востока", 1, -1),
    ):
        eye = [centre[0] + dx * 0.75 * span, 0.7 * span, centre[2] + dz * 0.75 * span]
        views.append({"id": view_id, "label": label, "camera": _camera(eye, centre, 45)})
    depth = bz1 - bz0
    eye = [centre[0], EYE_HEIGHT_M, bz1 + 1.4 * depth]
    views.append(
        {
            "id": "street-s",
            "label": "Дом с юга, с высоты глаз",
            "camera": _camera(eye, [centre[0], top / 2, bz1], 50),
        }
    )

    floor = {
        n.get("parentId"): float(n.get("elevation") or 0)
        for n in nodes.values()
        if n.get("type") == "slab" and n.get("plateRole") == "base"
    }
    for zone in nodes.values():
        polygon = zone.get("polygon") if zone.get("type") == "zone" else None
        if not polygon or len(polygon) < 3 or zone.get("spaceRole", "room") != "room":
            continue
        cx = sum(p[0] for p in polygon) / len(polygon)
        cz = sum(p[1] for p in polygon) / len(polygon)
        level = zone.get("parentId")
        pieces = [
            n for n in nodes.values() if n.get("type") == "item" and n.get("parentId") == level
        ]
        x, z = _standpoint(polygon, walls, pieces)
        base = floor.get(level, 0.0)
        eye = [x, base + EYE_HEIGHT_M, z]
        if math.hypot(x - cx, z - cz) < 0.1:  # a room too tight for a corner: along its length
            x0, z0, x1, z1 = _bounds(polygon)
            cx, cz = (x1, z) if x1 - x0 > z1 - z0 else (x, z1)
        target = [2 * cx - eye[0], base + 1.2, 2 * cz - eye[2]]
        views.append(
            {
                "id": f"room-{zone['id']}",
                "label": f"Внутри: {zone.get('name') or 'помещение'}",
                "camera": _camera(eye, target, 75),
            }
        )
    return views
