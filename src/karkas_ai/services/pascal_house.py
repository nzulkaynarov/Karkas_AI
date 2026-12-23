"""The house in the Pascal project follows the measurements (plan package 2.5).

The master project is rebuilt from the measurement table and the base model inside the
same rebuild transaction as the house's other derived artifacts. What people put into the
project — catalog furniture (``item`` nodes) and own models (``imported-mesh`` with
``metadata.kind = karkas-own-model``) — is carried over: taken out before the house is
rebuilt and put back after, on the occupied level, on the matching wall for items hung on a
wall, or under the ceiling over the same spot for lamps. What they painted is carried too:
the floor, wall and ceiling finishes of a room (the room of the same name) and the paint of
walls, openings and the roof. A piece whose wall is gone is reported, not silently dropped.

If anything fails, the project is put back as it was (the whole graph saved before the
rebuild is written over it). The record ``pascal/house_build.json`` keeps the SHA-256 of the
base models the project was built from, so the freshness check flags a stale project.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from karkas_ai.services.pascal_mcp import PascalMcp
from karkas_ai.services.site_freshness import current_sources

logger = logging.getLogger(__name__)

RECORD = Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/pascal/house_build.json")
OWN_MODEL_KIND = "karkas-own-model"
#: A part of the plot around the house (scripts/build_pascal_context.py builds them).
PLOT_KIND = "karkas-plot-part"
_NOT_FOR_CREATE = {"id", "object", "parentId", "children"}
WALL_MATCH_M = 0.5
# A room's finishes (Pascal's `set_zone_intent` fields): the whole field, or the part of it
# that is a finish and not a size.
_ROOM_LOOK: dict[str, tuple[str, ...] | None] = {
    "floor": ("finish", "regions"),
    "ceiling": ("regions",),
    "wallMaterial": None,
    "floorStepFinish": None,
    "floorEdgeFinish": None,
}
# What Pascal's Paint writes on the other parts of the house.
_PAINTED = ("wall", "window", "door", "slab", "ceiling", "roof", "roof-segment")
_PAINT = re.compile(r"^(?:slots|faceRegions|(?:.*M|m)aterial(?:Preset)?)$")

SHELL_TYPES = ("wall", "window", "door", "slab", "roof", "roof-segment", "level")


def shell_fingerprint(graph: dict[str, Any]) -> str:
    """SHA-256 of the house's sizes (walls, openings, floors, roof) to the millimetre.

    Furniture, light and room finishes are not in it: they may change in the editor; the
    sizes change only through an issue and a rebuild, which records the new fingerprint.
    """

    def norm(value: Any) -> Any:
        if isinstance(value, float):
            return round(value, 3)
        if isinstance(value, list):
            return [norm(v) for v in value]
        return value

    keep = ("start", "end", "thickness", "height", "width", "position", "elevation", "polygon")
    rows = sorted(
        json.dumps(
            [n.get("type"), *(norm(n.get(k)) for k in keep)], ensure_ascii=False, default=str
        )
        for n in graph["nodes"].values()
        if n.get("type") in SHELL_TYPES
    )
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()


def recorded_shell(repo_root: Path) -> str | None:
    path = repo_root / RECORD
    if not path.is_file():
        return None
    shell = json.loads(path.read_text(encoding="utf-8")).get("shell")
    return str(shell) if shell is not None else None


def is_carried(node: dict[str, Any]) -> bool:
    if node.get("type") == "item":
        return True
    meta = node.get("metadata") or {}
    return node.get("type") == "imported-mesh" and meta.get("kind") == OWN_MODEL_KIND


def _wall_key(node: dict[str, Any]) -> tuple[float, float, float, float] | None:
    start, end = node.get("start"), node.get("end")
    if not (isinstance(start, list) and isinstance(end, list)):
        return None
    return (float(start[0]), float(start[1]), float(end[0]), float(end[1]))


def _wall_distance(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    same = math.dist(a[:2], b[:2]) + math.dist(a[2:], b[2:])
    flipped = math.dist(a[:2], b[2:]) + math.dist(a[2:], b[:2])
    return min(same, flipped) / 2


def inside(p: tuple[float, float], polygon: list[list[float]]) -> bool:
    x, z = p
    hit = False
    for (x0, z0), (x1, z1) in zip(polygon, polygon[1:] + polygon[:1], strict=True):
        if (z0 > z) != (z1 > z) and x < x0 + (z - z0) * (x1 - x0) / (z1 - z0):
            hit = not hit
    return hit


def carried_nodes(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """People's pieces in the project, parents before children, with where they hang."""
    nodes: dict[str, dict[str, Any]] = graph["nodes"]
    out = []

    def visit(node_id: str) -> None:
        node = nodes[node_id]
        parent = nodes.get(node.get("parentId") or "", {})
        out.append(
            {
                "old_id": node_id,
                "name": node.get("name") or node.get("type"),
                "parent_id": node.get("parentId"),
                "parent_type": parent.get("type"),
                "wall": _wall_key(parent) if parent.get("type") == "wall" else None,
                "node": {k: v for k, v in node.items() if k not in _NOT_FOR_CREATE},
            }
        )
        for child in node.get("children") or []:
            if child in nodes and is_carried(nodes[child]):
                visit(child)

    for node_id, node in nodes.items():
        parent = nodes.get(node.get("parentId") or "", {})
        if is_carried(node) and not is_carried(parent):
            visit(node_id)
    return out


def _occupied_level(pascal: PascalMcp) -> str:
    levels = pascal.call("list_levels", {})["levels"]
    return str(next(item["id"] for item in levels if item["role"] == "occupied"))


def restore_carried(
    pascal: PascalMcp, carried: list[dict[str, Any]]
) -> tuple[list[str], list[str]]:
    """Put the pieces back into the rebuilt house; returns (kept, lost) names."""
    if not carried:
        return [], []
    level = _occupied_level(pascal)
    nodes = list(pascal.call("get_scene", {})["nodes"].values())
    walls = {
        n["id"]: key for n in nodes if n["type"] == "wall" and (key := _wall_key(n)) is not None
    }
    ceilings = {n["id"]: n["polygon"] for n in nodes if n["type"] == "ceiling" and n.get("polygon")}
    new_ids: dict[str, str] = {}
    kept: list[str] = []
    lost: list[str] = []
    for piece in carried:
        if piece["parent_id"] in new_ids:
            parent = new_ids[piece["parent_id"]]
        elif piece["parent_type"] == "wall":
            near = min(
                walls.items(), key=lambda w: _wall_distance(w[1], piece["wall"]), default=None
            )
            if near is None or _wall_distance(near[1], piece["wall"]) > WALL_MATCH_M:
                lost.append(piece["name"])
                continue
            parent = near[0]
        elif piece["parent_type"] == "ceiling":
            # A ceiling item keeps its place in the plan of the level.
            x, _, z = piece["node"].get("position") or (math.inf, 0.0, math.inf)
            over = next((i for i, shape in ceilings.items() if inside((x, z), shape)), None)
            if over is None:
                lost.append(piece["name"])
                continue
            parent = over
        elif piece["parent_type"] in {"level", None}:
            parent = level
        else:
            lost.append(piece["name"])
            continue
        answer = pascal.call(
            "apply_patch",
            {"patches": [{"op": "create", "parentId": parent, "node": piece["node"]}]},
        )
        created = (answer.get("createdIds") or [None])[0]
        if created is None:
            lost.append(piece["name"])
            continue
        new_ids[piece["old_id"]] = created
        kept.append(piece["name"])
    return kept, lost


def _room_look(zone: dict[str, Any]) -> dict[str, Any]:
    look: dict[str, Any] = {}
    for key, parts in _ROOM_LOOK.items():
        value = zone.get(key)
        if parts is not None:
            value = (
                {p: value[p] for p in parts if value.get(p)} if isinstance(value, dict) else None
            )
        if value:
            look[key] = value
    return look


def _paint(node: dict[str, Any]) -> dict[str, Any]:
    """The paint a person put on a part of the house: what differs from the build's own."""
    base = (node.get("metadata") or {}).get("authorSceneBase") or {}
    return {k: v for k, v in node.items() if _PAINT.match(k) and v and v != base.get(k)}


def plot_part(node: dict[str, Any]) -> str | None:
    """The name of the part of the plot this node is, or None."""
    meta = node.get("metadata") or {}
    return str(meta["part"]) if meta.get("kind") == PLOT_KIND and meta.get("part") else None


def plot_places(graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Where people moved, turned or hid a part of the plot, by the part's name."""
    out = {}
    for node in graph["nodes"].values():
        part = plot_part(node)
        if part is None:
            continue
        place: dict[str, Any] = {}
        if node.get("position") != node["metadata"].get("origin"):
            place["position"] = node.get("position")
        if any(node.get("rotation") or []):
            place["rotation"] = node["rotation"]
        if node.get("visible") is False:
            place["visible"] = False
        if place:
            out[part] = place
    return out


def restore_plot(pascal: PascalMcp, places: dict[str, dict[str, Any]]) -> None:
    """Put the parts of the rebuilt plot back where people had them."""
    if not places:
        return
    nodes = pascal.call("get_scene", {})["nodes"]
    patches = [
        {"op": "update", "id": i, "data": places[part]}
        for i, n in nodes.items()
        if (part := plot_part(n)) in places
    ]
    if patches:
        pascal.call("apply_patch", {"patches": patches})


def house_looks(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """What people painted on the house: per room and per part, with how to find it again."""
    out = []
    for node in graph["nodes"].values():
        look = _room_look(node) if node.get("type") == "zone" else {}
        if node.get("type") in _PAINTED:
            look = _paint(node)
        if look:
            wall = _wall_key(node) if node["type"] == "wall" else None
            out.append({"node": node, "wall": wall, "look": look})
    return out


def _look_name(node: dict[str, Any]) -> str:
    return f"отделка: {node.get('name') or node['type']}"


def restore_looks(pascal: PascalMcp, looks: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Paint the rebuilt house as it was; returns (kept, lost) names."""
    if not looks:
        return [], []
    graph = pascal.call("get_scene", {})
    nodes = list(graph["nodes"].values())
    materials = set(graph.get("materials") or {})
    kept: list[str] = []
    lost: list[str] = []
    for item in looks:
        old, look = item["node"], item["look"]
        same = [n for n in nodes if n["type"] == old["type"]]
        if item["wall"] is not None:
            # Only a wall drawn the same way round: its faces a and b are where they were.
            found = next(
                (
                    n
                    for n in same
                    if (key := _wall_key(n)) is not None
                    and math.dist(key[:2], item["wall"][:2]) <= WALL_MATCH_M
                    and math.dist(key[2:], item["wall"][2:]) <= WALL_MATCH_M
                ),
                None,
            )
        else:
            named = [n for n in same if n.get("name") == old.get("name")]
            found = named[0] if len(named) == 1 else None
        # A colour made in the project is gone with it if the rebuild cleared the materials.
        own = set(re.findall(r'"scene:([^"]+)"', json.dumps(look)))
        if found is None or own - materials:
            lost.append(_look_name(old))
            continue
        if old["type"] == "zone":
            pascal.call("set_zone_intent", {"zoneId": found["id"], "patch": look})
        else:
            pascal.call(
                "apply_patch", {"patches": [{"op": "update", "id": found["id"], "data": look}]}
            )
        kept.append(_look_name(old))
    return kept, lost


def rebuild_house(
    repo_root: Path,
    scene: str,
    build: Callable[[str], None],
    attach_plot: Callable[[str], None] | None = None,
    pascal: PascalMcp | None = None,
) -> dict[str, Any]:
    """Rebuild the house in the project, carry people's pieces over, record the sources."""
    pascal = pascal or PascalMcp()
    pascal.call("load_scene", {"id": scene})
    before = pascal.call("get_scene", {})
    carried = carried_nodes(before)
    looks = house_looks(before)
    places = plot_places(before)
    try:
        build(scene)
        if attach_plot is not None:
            attach_plot(scene)
        pascal.call("load_scene", {"id": scene})
        kept, lost = restore_carried(pascal, carried)
        painted, unpainted = restore_looks(pascal, looks)
        restore_plot(pascal, places)
    except Exception:
        logger.exception("Pascal house rebuild failed; putting the project back")
        current = pascal.call("get_project_status", {"id": scene})["version"]
        pascal.call(
            "save_scene",
            {
                "id": scene,
                "name": "Возврат после неудачной пересборки дома",
                "graph": before,
                "includeCurrentScene": False,
                "expectedVersion": current,
                "saveMode": "checkpoint",
            },
        )
        pascal.call("load_scene", {"id": scene})
        raise
    status = pascal.call("get_project_status", {"id": scene})
    after = pascal.call("get_scene", {})
    record = {
        "scene": scene,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "pascal_version": status.get("version"),
        "sources": current_sources(repo_root / "01_BASE_GEOMETRY"),
        "shell": shell_fingerprint(after),
        "carried_over": kept + painted,
        "not_carried_over": lost + unpainted,
    }
    path = repo_root / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return record
