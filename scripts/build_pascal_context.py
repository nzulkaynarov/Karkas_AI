"""The plot around the EH as a reference model in the Pascal project.

    uv run python scripts/build_pascal_context.py --scene yangibazar

The house EH is built natively in Pascal (scripts/pascal_build_eh.py). Everything else on the
plot — the new house NH, the sauna SB, landscaping — has no measured data yet (NH's walls,
floors and heights are unknown in params.py): it is SketchUp intent, so it goes into Pascal as
reference models, not as walls and rooms. Each part a person would point at (the new house's
storeys and roof, the sauna, the fence, the plants) is its own `imported-mesh` node, which can
be selected, moved and hidden; the parts are data (``pascal_plot_groups.json``). (A scan is an
editor-only layer; an item with its own GLB is fetched by the viewer from editor.pascal.app,
the stock runtime's asset host, not from this server.)

1. The site model without the house, a GLB per part (scripts/site_composite_worker.py, CAD
   runtime Python).
2. Headless Blender joins each part into one mesh per material: the viewer draws one call per
   material, not one per element (the old furnish scene drew 380+).
3. The triangles (one primitive per material, in Pascal's frame, mm precision) replace the
   project's former parts. Where a person moved, turned or hid a part, it stays so.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO_ROOT / "src"), str(REPO_ROOT)]

from karkas_ai.services.pascal_house import PLOT_KIND, plot_part, plot_places  # noqa: E402
from karkas_ai.services.pascal_mcp import PascalMcp  # noqa: E402
from karkas_ai.services.pascal_models import glb_primitives  # noqa: E402
from karkas_ai.services.site_freshness import current_sources  # noqa: E402
from scripts.render_views import DEFAULT_BLENDER_CMD  # noqa: E402
from scripts.run_dh_engine import resolve_freecad_python  # noqa: E402

WORKER = REPO_ROOT / "scripts" / "site_composite_worker.py"
OUT_DIR = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "pascal"
#: The plot was one node with this name before 2026-12-22.
SCAN_NAME = "Участок (справочно, SketchUp)"
GROUPS = REPO_ROOT / "02_WORK_IN_PROGRESS/D01_Architecture_Layout/pascal_plot_groups.json"
# The building of the site model that the native scene builds itself, and the margin around
# its measured walls inside which the site model's old copy of it is left out.
HOUSE_BUILDING = "EH"
FOOTPRINT_TOLERANCE_M = 0.2

JOIN = """
import bpy, glob, os, sys
src, out = sys.argv[sys.argv.index("--") + 1:]
for path in sorted(glob.glob(os.path.join(src, "*.glb"))):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=path)
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.join()
    name = os.path.join(out, os.path.basename(path))
    bpy.ops.export_scene.gltf(filepath=name, export_format="GLB", use_selection=True)
    print("JOINED", len(meshes))
"""


def build_parts(tmp: Path) -> tuple[list[tuple[str, bytes]], dict[str, int]]:
    """[(part's name, GLB)] of the plot without the house, and its elements by building."""
    base = REPO_ROOT / "01_BASE_GEOMETRY"
    groups = json.loads(GROUPS.read_text(encoding="utf-8"))["groups"]
    raw, joined = tmp / "raw", tmp / "joined"
    raw.mkdir()
    joined.mkdir()
    inventory, cfg = tmp / "inventory.json", tmp / "cfg.json"
    cfg.write_text(
        json.dumps(
            {
                "site_ifc": str(base / "yangibazar.ifc"),
                "house_ifc": str(base / "dream_home.ifc"),
                "house_building": HOUSE_BUILDING,
                "footprint_tolerance_m": FOOTPRINT_TOLERANCE_M,
                "include_house": False,
                "groups": groups,
                "groups_dir": str(raw),
                "out_inventory": str(inventory),
            }
        ),
        encoding="utf-8",
    )
    subprocess.run(
        [str(resolve_freecad_python(None)), str(WORKER), str(cfg)],
        check=True,
        capture_output=True,
        text=True,
        timeout=600,
    )
    script = tmp / "join.py"
    script.write_text(JOIN, encoding="utf-8")
    blender = [str(DEFAULT_BLENDER_CMD), "-b", "--factory-startup", "--python", str(script)]
    subprocess.run(
        [*blender, "--", str(raw), str(joined)],
        check=True,
        capture_output=True,
        text=True,
        timeout=600,
    )
    data = json.loads(inventory.read_text(encoding="utf-8"))
    if data["ungrouped"]:
        raise RuntimeError(f"elements in no part of the plot: {data['ungrouped'][:10]}")
    parts = [
        (row["name"], (joined / f"{i}.glb").read_bytes())
        for i, row in enumerate(groups)
        if (joined / f"{i}.glb").is_file()
    ]
    return parts, {b: sum(c.values()) for b, c in data["from_site_model"].items()}


def centred(
    primitives: list[dict[str, object]],
) -> tuple[list[float], list[dict[str, object]]]:
    """The part's own origin at the middle of its plan, so it turns about itself."""
    xs = [v for p in primitives for v in p["positions"][0::3]]  # type: ignore[index]
    zs = [v for p in primitives for v in p["positions"][2::3]]  # type: ignore[index]
    cx, cz = round((min(xs) + max(xs)) / 2, 3), round((min(zs) + max(zs)) / 2, 3)
    shift = (cx, 0.0, cz)
    out = []
    for p in primitives:
        moved = [round(v - shift[i % 3], 3) for i, v in enumerate(p["positions"])]  # type: ignore[arg-type]
        out.append({**p, "positions": moved})
    return [cx, 0.0, cz], out


def attach_plot_context(scene: str) -> None:
    """Build the parts of the plot and put them into the Pascal project `scene`."""
    with tempfile.TemporaryDirectory(prefix="karkas_pascal_ctx_") as tmp:
        parts, elements = build_parts(Path(tmp))
    sha = hashlib.sha256(b"".join(data for _, data in parts)).hexdigest()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "plot_context.json").write_text(
        json.dumps(
            {
                "kind": "pascal_plot_context",
                "built_at": datetime.now(UTC).isoformat(),
                "sha256": sha,
                "sources": current_sources(REPO_ROOT / "01_BASE_GEOMETRY"),
                "elements_by_building": elements,
                "parts": [name for name, _ in parts],
                "left_out": (
                    f"{HOUSE_BUILDING} inside its measured walls (+{FOOTPRINT_TOLERANCE_M} m)"
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    pascal = PascalMcp()
    pascal.call("load_scene", {"id": scene})
    graph = pascal.call("get_scene", {})
    level = next(
        i["id"] for i in pascal.call("list_levels", {})["levels"] if i["role"] == "occupied"
    )
    moved = plot_places(graph)
    patches: list[dict[str, object]] = [
        {"op": "delete", "id": n["id"]}
        for n in graph["nodes"].values()
        if plot_part(n) is not None or n.get("name") == SCAN_NAME
    ]
    for name, data in parts:
        position, primitives = centred(glb_primitives(data))
        node = {
            "type": "imported-mesh",
            "name": name,
            "position": position,
            "rotation": [0, 0, 0],
            "primitives": primitives,
            "metadata": {
                "kind": PLOT_KIND,
                "part": name,
                "origin": position,
                "source": "01_BASE_GEOMETRY/yangibazar.ifc (SketchUp intent), without EH",
                "sha256": hashlib.sha256(data).hexdigest(),
            },
        }
        patches.append({"op": "create", "parentId": level, "node": {**node, **moved.get(name, {})}})
    pascal.call("apply_patch", {"patches": patches})
    print(f"plot context: {len(parts)} parts, sha256 {sha[:12]}, elements {elements}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scene", required=True, help="Pascal project id, e.g. yangibazar")
    attach_plot_context(parser.parse_args().scene)
    return 0


if __name__ == "__main__":
    sys.exit(main())
