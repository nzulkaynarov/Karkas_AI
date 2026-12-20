"""Rebuild the whole-plot preview of 01_BASE_GEOMETRY from the site and house models.

The site model (yangibazar.ifc) still holds the house EH as it was before the LiDAR survey;
the house model (dream_home.ifc) holds it after. This script puts the measured house on the
plot (scripts/site_composite_worker.py, CAD runtime Python) and from that composite renders
the four views and preview.glb (scripts/render_views.py, headless Blender). The previous
files are archived to 99_ARCHIVE first. scene_inventory.json records what came from which
model and the SHA-256 of both sources, so a later change of either model shows up as stale
(karkas_ai.services.site_freshness).

    uv run python scripts/build_site_composite.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from karkas_ai.services.site_freshness import INVENTORY_NAME, current_sources  # noqa: E402
from scripts.render_views import DEFAULT_BLENDER_CMD, render_model_views  # noqa: E402
from scripts.run_dh_engine import resolve_freecad_python  # noqa: E402

WORKER = Path(__file__).resolve().parent / "site_composite_worker.py"
#: The building of the site model that dream_home.ifc replaces.
HOUSE_BUILDING = "EH"
#: Elements of the old EH whose centre lies this far outside the measured walls still count as
#: the house (plaster, sills); the veranda lies well beyond it.
FOOTPRINT_TOLERANCE_M = 0.2
VIEW_NAMES = ("front.png", "top.png", "side.png", "iso.png")


def _archive(base_dir: Path, archive_root: Path, names: list[str]) -> Path | None:
    present = [n for n in names if (base_dir / n).is_file()]
    if not present:
        return None
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dest = archive_root / "01_BASE_GEOMETRY" / f"{stamp}_site_composite"
    suffix = 1
    while dest.exists():
        dest = archive_root / "01_BASE_GEOMETRY" / f"{stamp}_site_composite_{suffix}"
        suffix += 1
    for name in present:
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(base_dir / name, target)
    return dest


def build_site_composite(
    repo_root: Path = REPO_ROOT,
    freecad_cmd: Path | None = None,
    blender_cmd: Path | None = None,
) -> dict[str, Any]:
    base_dir = repo_root / "01_BASE_GEOMETRY"
    site_ifc, house_ifc = base_dir / "yangibazar.ifc", base_dir / "dream_home.ifc"
    for path in (site_ifc, house_ifc):
        if not path.is_file():
            raise FileNotFoundError(f"Base model not found: {path}")
    fc_python = resolve_freecad_python(freecad_cmd)
    blender = blender_cmd or DEFAULT_BLENDER_CMD
    sources = current_sources(base_dir)

    with tempfile.TemporaryDirectory(prefix="karkas_site_") as tmp:
        tmp_dir = Path(tmp)
        composite = tmp_dir / "composite.glb"
        inventory_tmp = tmp_dir / "inventory.json"
        cfg = tmp_dir / "cfg.json"
        cfg.write_text(
            json.dumps(
                {
                    "site_ifc": str(site_ifc),
                    "house_ifc": str(house_ifc),
                    "house_building": HOUSE_BUILDING,
                    "footprint_tolerance_m": FOOTPRINT_TOLERANCE_M,
                    "out_glb": str(composite),
                    "out_inventory": str(inventory_tmp),
                }
            ),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [str(fc_python), str(WORKER), str(cfg)],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        if proc.returncode != 0 or not composite.is_file():
            raise RuntimeError(
                f"Site composite failed (code {proc.returncode}): "
                f"{(proc.stderr or proc.stdout).strip()[-800:]}"
            )
        out_dir = tmp_dir / "out"
        views = render_model_views(
            input_path=composite,
            output_dir=out_dir,
            blender_cmd=blender,
            source_unit="m",
            preview_glb=out_dir / "preview.glb",
        )

        archived = _archive(
            base_dir,
            repo_root / "99_ARCHIVE",
            ["preview.glb", INVENTORY_NAME, *(f"views/{n}" for n in VIEW_NAMES)],
        )
        (base_dir / "views").mkdir(parents=True, exist_ok=True)
        shutil.copy2(out_dir / "preview.glb", base_dir / "preview.glb")
        for name in VIEW_NAMES:
            shutil.copy2(out_dir / "views" / name, base_dir / "views" / name)

        built_at = datetime.now(UTC).isoformat()
        inventory: dict[str, Any] = {
            "kind": "site_composite",
            "built_at": built_at,
            "sources": sources,
            "house_building": HOUSE_BUILDING,
            **json.loads(inventory_tmp.read_text(encoding="utf-8")),
        }
        (base_dir / INVENTORY_NAME).write_text(
            json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    report_path = base_dir / "geometry_report.json"
    if report_path.is_file():
        report = json.loads(report_path.read_text(encoding="utf-8"))
        report.update(
            {
                "preview_glb": "preview.glb",
                "preview_glb_kb": round((base_dir / "preview.glb").stat().st_size / 1024),
                "views": [f"views/{n}" for n in VIEW_NAMES],
                "blender_bounds_mm": views.get("bounds_mm"),
                "site_composite_built_at": built_at,
            }
        )
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "built_at": built_at,
        "meshes": views.get("meshes_count"),
        "bounds_mm": views.get("bounds_mm"),
        "archived_to": str(archived.relative_to(repo_root)) if archived else None,
    }


def main() -> int:
    result = build_site_composite()
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
