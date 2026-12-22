"""Objects of true size for the 3D model: furniture, fixtures, later the points of the trades.

The editor's own catalog is a small foreign one (a toilet of 1 × 1 m, a stove of 1 × 1 m).
The library is data: a small three.js module per kind and sizes per product
(``src/karkas_ai/pascal_objects/``). Pascal compiles a module in its sandbox once; the piece
stands in the project as an ordinary object the person moves, turns, paints and copies.

A place is said the way people measure it: the room, and the distance of the piece's centre
from the room's inner north-west corner (east, south), in millimetres.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from karkas_ai.services.pascal_mcp import PascalMcp
from karkas_ai.services.room_layout import clear_rect

LIBRARY_DIR = Path(__file__).resolve().parents[1] / "pascal_objects"
REASON = "a piece of true size: the editor's catalog has none"


class ObjectLibraryError(ValueError):
    """The piece or its place is not known; the text is for the person who asked."""


@dataclass(frozen=True)
class Piece:
    """One piece to stand in a room: centre `east`, `south` (mm) from the north-west corner."""

    room: str
    key: str
    east: int
    south: int
    turn: int = 0
    size: dict[str, float] = field(default_factory=dict)


def library() -> dict[str, dict[str, Any]]:
    data = json.loads((LIBRARY_DIR / "library.json").read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("$")}


def module_code(module: str) -> str:
    return "\n".join(
        (LIBRARY_DIR / name).read_text(encoding="utf-8") for name in ("_prelude.js", f"{module}.js")
    )


def _brief(what: str) -> dict[str, Any]:
    """What the editor asks for before any object is placed: what is asked and what stays."""

    def fixed(reading: str) -> dict[str, str]:
        return {"kind": "bounded", "quote": what, "reading": reading}

    none = {"none": "only the named pieces are asked"}
    keys = ("textiles", "light", "windows", "walls", "floor", "plants", "objects")
    return {
        "source": "open",
        "sourceQuote": what,
        "vision": "Pieces of true size at the places given; the house stands as it is.",
        "axes": {
            "action": fixed("place the named pieces"),
            "size": fixed("the sizes given"),
            "pieces": {**fixed("the named pieces"), "extent": "exact"},
            "openings": fixed("doors and windows stay"),
            "style": fixed("plain, the designer chooses later"),
            "materials": fixed("plain, the designer chooses later"),
            "dressing": fixed("nothing beyond the named pieces"),
        },
        "beyond": {k: none for k in (*keys, "smallFurniture")},
    }


def spot(scene: dict[str, Any], piece: Piece) -> tuple[str, list[float], dict[str, float]]:
    """Level, position in the model and sizes of a piece; refuses what does not fit the room."""
    items = library()
    if piece.key not in items:
        raise ObjectLibraryError(f"Нет такого предмета: «{piece.key}».")
    size = {**items[piece.key]["params"], **piece.size}
    nodes = scene["nodes"]
    zone = next(
        (n for n in nodes.values() if n.get("type") == "zone" and n.get("name") == piece.room), None
    )
    if zone is None:
        raise ObjectLibraryError(f"Нет такой комнаты: «{piece.room}».")
    walls = [n for n in nodes.values() if n.get("type") == "wall"]
    west, east, north, south = clear_rect(zone, walls)
    across = piece.turn % 180 == 90
    w, d = (size["depth"], size["width"]) if across else (size["width"], size["depth"])
    x, z = west + piece.east / 1000, north + piece.south / 1000
    out = max(west - (x - w / 2), x + w / 2 - east, north - (z - d / 2), z + d / 2 - south)
    if out > 0.005:
        raise ObjectLibraryError(
            f"{items[piece.key]['name']} в помещении «{piece.room}» заходит в стену "
            f"на {round(out * 1000)} мм."
        )
    return str(zone["parentId"]), [round(x, 4), 0.0, round(z, 4)], size


def brief(pascal: PascalMcp, names: list[str]) -> None:
    """Record what is about to be placed: the editor's own step before any object."""
    what = "; ".join(sorted(set(names)))
    pascal.call("design_brief", _brief(what if len(what) <= 280 else f"{what[:277]}…"))


def add(
    pascal: PascalMcp,
    key: str,
    parent: str,
    position: list[float],
    *,
    size: dict[str, float],
    turn: int | None = None,
    side: str | None = None,
) -> str:
    """One object under its host; returns the node's id."""
    item = library()[key]
    args: dict[str, Any] = {
        "name": item["name"],
        "category": item["category"],
        "reason": REASON,
        "code": module_code(item["module"]),
        "params": size,
        "exact": True,
        "parentId": parent,
        "position": position,
        "tags": [key.replace("_", "-")],
    }
    if turn is not None:
        args["rotation"] = turn
    if side is not None:
        args["side"] = side
    answer = pascal.call("add_object", args)
    node_id = answer.get("nodeId") or answer.get("id") or (answer.get("node") or {}).get("id")
    if not node_id:
        raise ObjectLibraryError(f"{item['name']}: редактор не вернул номер предмета.")
    return str(node_id)


def place(pascal: PascalMcp, scene_id: str, pieces: list[Piece]) -> list[str]:
    """Stand the pieces in the project; every place is checked before the first is placed."""
    pascal.call("load_scene", {"id": scene_id})
    scene = pascal.call("get_scene", {})
    spots = [spot(scene, p) for p in pieces]
    names = library()
    brief(pascal, [names[p.key]["name"] for p in pieces])
    return [
        add(pascal, piece.key, level, position, size=size, turn=piece.turn)
        for piece, (level, position, size) in zip(pieces, spots, strict=True)
    ]


def footprint(node: dict[str, Any]) -> tuple[float, float, float, float]:
    """West, east, north, south edges of a piece standing square to the walls."""
    x, _, z = node["position"]
    w, _, d = node["asset"]["dimensions"]
    scale = node.get("scale") or [1, 1, 1]
    w, d = w * scale[0], d * scale[2]
    if round(math.degrees(float((node.get("rotation") or [0, 0, 0])[1]))) % 180 == 90:
        w, d = d, w
    return x - w / 2, x + w / 2, z - d / 2, z + d / 2
