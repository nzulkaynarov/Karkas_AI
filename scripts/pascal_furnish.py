"""Stand the draft layout of the house in the Pascal project, pieces of true size.

    uv run python scripts/pascal_furnish.py --scene yangibazar          # checks the places only
    uv run python scripts/pascal_furnish.py --scene yangibazar --apply  # replaces floor pieces

The layout is data (``pascal_layout_eh.json``). --apply takes out the floor pieces standing in
the rooms the layout names and stands the layout's instead; lamps, wall pieces, finishes and
own models stay. If anything fails, the project is put back as it was.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from karkas_ai.services import object_library  # noqa: E402
from karkas_ai.services.pascal_house import inside  # noqa: E402
from karkas_ai.services.pascal_mcp import PascalMcp  # noqa: E402

LAYOUT = ROOT / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "pascal_layout_eh.json"


def standing(scene: dict[str, Any], rooms: set[str]) -> list[str]:
    """Floor pieces in the rooms: what the layout replaces."""
    nodes = scene["nodes"]
    zones = [n for n in nodes.values() if n.get("type") == "zone" and n.get("name") in rooms]
    out = []
    for i, n in nodes.items():
        if n.get("type") != "item" or nodes.get(n.get("parentId") or "", {}).get("type") != "level":
            continue
        x, _, z = n["position"]
        if any(inside((x, z), zone["polygon"]) for zone in zones):
            out.append(i)
    return out


def furnish(pascal: PascalMcp, scene_id: str, pieces: list[object_library.Piece]) -> None:
    pascal.call("load_scene", {"id": scene_id})
    before = pascal.call("get_scene", {})
    for p in pieces:
        object_library.spot(before, p)
    old = standing(before, {p.room for p in pieces})
    try:
        if old:
            pascal.call("apply_patch", {"patches": [{"op": "delete", "id": i} for i in old]})
        object_library.place(pascal, scene_id, pieces)
    except Exception:
        version = pascal.call("get_project_status", {"id": scene_id})["version"]
        pascal.call(
            "save_scene",
            {
                "id": scene_id,
                "name": "Возврат после неудачной расстановки",
                "graph": before,
                "includeCurrentScene": False,
                "expectedVersion": version,
                "saveMode": "checkpoint",
            },
        )
        raise
    print(f"replaced {len(old)} pieces with {len(pieces)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scene", required=True)
    parser.add_argument("--layout", type=Path, default=LAYOUT)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    data = json.loads(args.layout.read_text(encoding="utf-8"))
    pieces = [object_library.Piece(**p) for p in data["pieces"]]
    pascal = PascalMcp()
    pascal.call("load_scene", {"id": args.scene})
    scene = pascal.call("get_scene", {})
    bad = []
    for p in pieces:
        try:
            object_library.spot(scene, p)
        except object_library.ObjectLibraryError as exc:
            bad.append(str(exc))
    print("\n".join(bad) or f"{len(pieces)} places fit their rooms")
    if bad or not args.apply:
        return 1 if bad else 0
    furnish(pascal, args.scene, pieces)
    issues = pascal.call("verify_scene", {}).get("issues", [])
    for issue in issues:
        if "default" not in issue["type"]:
            print(f"{issue['type']}: {issue['message'][:230]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
