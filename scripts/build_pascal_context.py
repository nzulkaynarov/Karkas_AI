"""The plot around the EH as a reference model in the Pascal project.

    uv run python scripts/build_pascal_context.py --scene yangibazar

The house EH is built natively in Pascal (scripts/pascal_build_eh.py). Everything else on the
plot — the new house NH, the sauna SB, landscaping — has no measured data yet (NH's walls,
floors and heights are unknown in params.py): it is SketchUp intent, so it goes into Pascal as
one reference model, not as editable elements: one `imported-mesh` node (Pascal's own kind
for "triangle geometry retained when an import has no native Pascal shape"), which the
viewer draws as well, so прораб and guests see the plot. (A scan is an editor-only layer; an
item with its own GLB is fetched by the viewer from editor.pascal.app, the stock runtime's
asset host, not from this server.)

1. The site model without the house (scripts/site_composite_worker.py, CAD runtime Python).
2. Headless Blender joins it into one mesh per material: the viewer draws one call per
   material, not one per element (the old furnish scene drew 380+).
3. The GLB is written to the D01 drafts with the SHA-256 of its sources, and its triangles
   (one primitive per material, in Pascal's frame, mm precision) replace the project's node
   «Участок (справочно, SketchUp)».
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO_ROOT / "src"), str(REPO_ROOT)]

from karkas_ai.services.site_freshness import current_sources  # noqa: E402
from scripts.pascal_build_eh import PascalMcp  # noqa: E402
from scripts.render_views import DEFAULT_BLENDER_CMD  # noqa: E402
from scripts.run_dh_engine import resolve_freecad_python  # noqa: E402

WORKER = REPO_ROOT / "scripts" / "site_composite_worker.py"
OUT_DIR = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "pascal"
SCAN_NAME = "Участок (справочно, SketchUp)"
# The building of the site model that the native scene builds itself, and the margin around
# its measured walls inside which the site model's old copy of it is left out.
HOUSE_BUILDING = "EH"
FOOTPRINT_TOLERANCE_M = 0.2

JOIN = """
import bpy, sys
src, out = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.join()
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", use_selection=True)
print("JOINED", len(meshes))
"""


def build_glb(tmp: Path) -> tuple[Path, dict[str, int]]:
    base = REPO_ROOT / "01_BASE_GEOMETRY"
    raw, inventory, cfg = tmp / "plot.glb", tmp / "inventory.json", tmp / "cfg.json"
    cfg.write_text(
        json.dumps(
            {
                "site_ifc": str(base / "yangibazar.ifc"),
                "house_ifc": str(base / "dream_home.ifc"),
                "house_building": HOUSE_BUILDING,
                "footprint_tolerance_m": FOOTPRINT_TOLERANCE_M,
                "include_house": False,
                "out_glb": str(raw),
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
    joined = tmp / "plot_joined.glb"
    script = tmp / "join.py"
    script.write_text(JOIN, encoding="utf-8")
    subprocess.run(
        [
            str(DEFAULT_BLENDER_CMD),
            "-b",
            "--factory-startup",
            "--python",
            str(script),
            "--",
            str(raw),
            str(joined),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=600,
    )
    counts = json.loads(inventory.read_text(encoding="utf-8"))["from_site_model"]
    return joined, {b: sum(c.values()) for b, c in counts.items()}


_COMPONENTS = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
_WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def glb_primitives(data: bytes) -> list[dict[str, object]]:
    """The GLB's triangles as Pascal imported-mesh primitives: positions in Pascal's frame
    (node rotation applied, Y up, metres rounded to mm), indices, the material's colour."""
    length = struct.unpack("<I", data[12:16])[0]
    gltf = json.loads(data[20 : 20 + length])
    blob = data[20 + length + 8 :]

    def read(index: int) -> list[float]:
        acc = gltf["accessors"][index]
        view = gltf["bufferViews"][acc["bufferView"]]
        fmt = _COMPONENTS[acc["componentType"]]
        count = acc["count"] * _WIDTH[acc["type"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        return list(struct.unpack_from(f"<{count}{fmt}", blob, start))

    out: list[dict[str, object]] = []
    for node in gltf["nodes"]:
        if "mesh" not in node:
            continue
        if node.get("translation") or node.get("scale") or node.get("matrix"):
            raise ValueError("the joined model is expected at the origin, unscaled")
        q = tuple(node.get("rotation", [0.0, 0.0, 0.0, 1.0]))
        for prim in gltf["meshes"][node["mesh"]]["primitives"]:
            raw = read(prim["attributes"]["POSITION"])
            positions: list[float] = []
            for i in range(0, len(raw), 3):
                positions.extend(round(c, 3) for c in _rotate(q, tuple(raw[i : i + 3])))
            material = gltf["materials"][prim["material"]] if "material" in prim else {}
            pbr = material.get("pbrMetallicRoughness", {})
            r, g, b, alpha = pbr.get("baseColorFactor", [0.58, 0.64, 0.72, 1.0])
            out.append(
                {
                    "positions": positions,
                    "indices": [int(i) for i in read(prim["indices"])],
                    "color": "#{:02x}{:02x}{:02x}".format(
                        *(round(255 * _to_srgb(c)) for c in (r, g, b))
                    ),
                    "opacity": round(alpha, 3),
                }
            )
    return out


def _to_srgb(linear: float) -> float:
    """glTF colour factors are linear; Pascal's primitive colour is an sRGB hex."""
    linear = min(max(linear, 0.0), 1.0)
    return 12.92 * linear if linear <= 0.0031308 else 1.055 * linear ** (1 / 2.4) - 0.055


def _rotate(q: tuple[float, ...], v: tuple[float, ...]) -> tuple[float, float, float]:
    x, y, z, w = q
    vx, vy, vz = v
    # v' = v + 2w(q×v) + 2q×(q×v)
    tx, ty, tz = 2 * (y * vz - z * vy), 2 * (z * vx - x * vz), 2 * (x * vy - y * vx)
    return (
        vx + w * tx + (y * tz - z * ty),
        vy + w * ty + (z * tx - x * tz),
        vz + w * tz + (x * ty - y * tx),
    )


def attach_plot_context(scene: str) -> None:
    """Build the plot context and put it into the Pascal project `scene`."""

    with tempfile.TemporaryDirectory(prefix="karkas_pascal_ctx_") as tmp:
        glb, elements = build_glb(Path(tmp))
        data = glb.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "plot_context.glb").write_bytes(data)
    (OUT_DIR / "plot_context.json").write_text(
        json.dumps(
            {
                "kind": "pascal_plot_context",
                "built_at": datetime.now(UTC).isoformat(),
                "sha256": sha,
                "sources": current_sources(REPO_ROOT / "01_BASE_GEOMETRY"),
                "elements_by_building": elements,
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
    nodes = pascal.call("get_scene", {})["nodes"]
    level = next(
        i["id"] for i in pascal.call("list_levels", {})["levels"] if i["role"] == "occupied"
    )
    primitives = glb_primitives(data)
    patches: list[dict[str, object]] = [
        {"op": "delete", "id": n["id"]}
        for n in nodes.values()
        if n["type"] in ("scan", "item", "imported-mesh") and n.get("name") == SCAN_NAME
    ]
    patches.append(
        {
            "op": "create",
            "parentId": level,
            "node": {
                "type": "imported-mesh",
                "name": SCAN_NAME,
                "primitives": primitives,
                "metadata": {
                    "source": "01_BASE_GEOMETRY/yangibazar.ifc (SketchUp intent), without EH",
                    "sha256": sha,
                },
            },
        }
    )
    print(json.dumps(pascal.call("apply_patch", {"patches": patches}), ensure_ascii=False)[:600])
    print(f"plot context: {len(data) // 1024} KB, sha256 {sha[:12]}, elements {elements}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scene", required=True, help="Pascal project id, e.g. yangibazar")
    attach_plot_context(parser.parse_args().scene)
    return 0


if __name__ == "__main__":
    sys.exit(main())
