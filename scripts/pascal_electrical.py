"""Electrical points of the house in the Pascal project: the draft by rules, and the sheets.

    uv run python scripts/pascal_electrical.py --scene yangibazar                 # what it proposes
    uv run python scripts/pascal_electrical.py --scene yangibazar --apply         # stands them
    uv run python scripts/pascal_electrical.py --scene yangibazar --sheets eo.pdf # sheets of now

--apply refuses when the model already has points or lamps: people's points are not replaced.
--apply --replace takes them all out first, the lamps too, and stands the draft anew: only for
a draft nobody has worked with yet. If anything fails, the project is put back as it was.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from karkas_ai.services import electrical, electrical_sheets  # noqa: E402
from karkas_ai.services.pascal_mcp import PascalMcp  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scene", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--sheets", type=Path)
    parser.add_argument("--title", default="Старый дом")
    args = parser.parse_args()
    pascal = PascalMcp()
    pascal.call("load_scene", {"id": args.scene})
    scene = pascal.call("get_scene", {})
    if args.sheets:
        version = pascal.call("get_project_status", {"id": args.scene})["version"]
        args.sheets.write_bytes(
            electrical_sheets.sheets_pdf(electrical.of_scene(scene), args.title, version)
        )
        print(f"{args.sheets}: {len(electrical.points(scene))} points")
        return 0
    there = electrical.points(scene)
    if there and not args.replace:
        print(f"the model already has {len(there)} points: nothing is proposed over them")
        return 1
    new, missed = electrical.draft(scene)
    for text in missed:
        print("no place:", text)
    print(f"{len(new)} points" + ("" if args.apply else " (dry run: add --apply)"))
    if not args.apply:
        return 0
    try:
        if there:
            print(f"taken out: {electrical.clear(pascal, args.scene)}")
        electrical.place(pascal, args.scene, new)
    except Exception:
        version = pascal.call("get_project_status", {"id": args.scene})["version"]
        pascal.call(
            "save_scene",
            {
                "id": args.scene,
                "name": "Возврат после неудачной расстановки электрики",
                "graph": scene,
                "includeCurrentScene": False,
                "expectedVersion": version,
                "saveMode": "checkpoint",
            },
        )
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
