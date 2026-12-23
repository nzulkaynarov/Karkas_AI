"""Sample files of the package standard, made from the object's real data.

    uv run python scripts/build_package_samples.py [--points-from-pascal]

Writes into 02_WORK_IN_PROGRESS/package_standard/ (outside Git):
- `Старый_дом.ifc`: the house for the author's own 3D program: plain names, one body per
  element (`services/base_export.py`);
- `ЭО_план.dxf`: the electrical section's drawing over the base's plan;
- `ЭО_точки.xlsx`: the same points as a table for a person;
- `ЭО_точки.csv`: the table as the portal keeps it;
- `ЭО_листы.pdf`: the fitter's sheets made from that table (`services/electrical_sheets.py`).

The table of points is `02_WORK_IN_PROGRESS/D02_Electrical_Automation/eo_points.csv`. With
`--points-from-pascal` it is first written from the points that still live in the Pascal
project (read only, once: plan step 0, item 2); without the flag the table on disk is used.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from karkas_ai.services import (  # noqa: E402
    base_export,
    base_plan,
    electrical,
    electrical_sheets,
    section_files,
)
from karkas_ai.services.object_library import LIBRARY_DIR, library  # noqa: E402

CAD_PYTHON = Path("/data/luna-cad/runtime/freecad/usr/bin/python")
POINTS = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation" / "eo_points.csv"
OUT = REPO_ROOT / "02_WORK_IN_PROGRESS" / "package_standard"
PASCAL_SCENE = "http://127.0.0.1:3211/api/scenes/yangibazar"


def rows_from_pascal() -> list[section_files.Row]:
    """The points as the Pascal project holds them today (read only)."""
    from karkas_ai.services import electrical

    with urllib.request.urlopen(PASCAL_SCENE, timeout=30) as response:  # noqa: S310
        scene = json.load(response)["graph"]
    return [
        section_files.Row(
            number=p.number,
            room=p.room,
            key=p.key,
            place=p.side,
            along=p.along,
            across=p.across,
            height=p.height,
            line=p.group,
            control=p.switch,
            length=p.length,
            turn=p.turn,
            x=round(p.x * 1000),
            y=round(-p.z * 1000),
            note=p.note,
        )
        for p in electrical.points(scene)
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--points-from-pascal", action="store_true")
    args = parser.parse_args()
    if args.points_from_pascal:
        POINTS.write_text(section_files.rows_csv(rows_from_pascal()), encoding="utf-8")
        print("table written:", POINTS.relative_to(REPO_ROOT))
    rows = section_files.parse_csv(POINTS.read_text(encoding="utf-8"))
    rules = json.loads((LIBRARY_DIR / "electrical_rules.json").read_text(encoding="utf-8"))
    lines = {key: str(group["name"]) for key, group in rules["groups"].items()}
    plan = base_plan.build(REPO_ROOT, CAD_PYTHON)
    OUT.mkdir(parents=True, exist_ok=True)
    doc = section_files.section_dxf(plan, rows, library())
    doc.saveas(OUT / "ЭО_план.dxf")
    (OUT / "ЭО_точки.xlsx").write_bytes(section_files.points_xlsx(rows, library(), lines))
    shutil.copyfile(POINTS, OUT / "ЭО_точки.csv")
    eo = electrical.of_table(plan, rows)
    (OUT / "ЭО_листы.pdf").write_bytes(electrical_sheets.sheets_pdf(eo, "Старый дом"))
    base_export.build(REPO_ROOT, CAD_PYTHON)
    drawn = section_files.read_dxf(doc)
    print(
        f"{len(rows)} points in the table, {len(drawn.points)} on the drawing, "
        f"{len(plan['walls'])} walls, {len(plan['rooms'])} rooms -> {OUT.relative_to(REPO_ROOT)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
