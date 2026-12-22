"""Electrical points of the house in the Pascal project: the draft by rules, and the sheets.

    uv run python scripts/pascal_electrical.py --scene yangibazar                 # what it proposes
    uv run python scripts/pascal_electrical.py --scene yangibazar --apply         # stands them
    uv run python scripts/pascal_electrical.py --scene yangibazar --sheets eo.pdf # sheets of now

--apply refuses when the model already has sockets or switches: people's points are not replaced.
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
    parser.add_argument("--sheets", type=Path)
    parser.add_argument("--title", default="Старый дом")
    args = parser.parse_args()
    pascal = PascalMcp()
    pascal.call("load_scene", {"id": args.scene})
    scene = pascal.call("get_scene", {})
    if args.sheets:
        version = pascal.call("get_project_status", {"id": args.scene})["version"]
        args.sheets.write_bytes(electrical_sheets.sheets_pdf(scene, args.title, version))
        print(f"{args.sheets}: {len(electrical.points(scene))} points")
        return 0
    there = [p for p in electrical.points(scene) if p.kind != "light"]
    if there:
        print(f"the model already has {len(there)} points: nothing is proposed over them")
        return 1
    new, missed = electrical.draft(scene)
    for text in missed:
        print("no place:", text)
    print(f"{len(new)} points" + ("" if args.apply else " (dry run: add --apply)"))
    if args.apply:
        electrical.place(pascal, args.scene, new)
    return 0


if __name__ == "__main__":
    sys.exit(main())
