"""Quantities and the plan of an object detailed in a file of its own.

    uv run python scripts/object_takeoff.py <object.ifc> [--name NAME] [--root ROOT]

Writes `<NAME>_объёмы.xlsx` and `<NAME>_план.pdf` into
`02_WORK_IN_PROGRESS/package_standard/<NAME>/` (outside Git). Changes nothing else.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from karkas_ai.config import get_settings  # noqa: E402
from karkas_ai.services import object_takeoff  # noqa: E402
from scripts.run_dh_engine import resolve_freecad_python  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path)
    parser.add_argument("--name", default="", help="the object's folder and file names")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args()
    cad = resolve_freecad_python(get_settings().freecad_cmd)
    try:
        made = object_takeoff.issue(args.root, args.file.resolve(), cad, args.name)
    except object_takeoff.TakeoffError as exc:
        print(exc)
        return 1
    print(f"{made['elements']} предметов → {made['folder']}")
    for name in made["files"]:
        print(" ", name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
