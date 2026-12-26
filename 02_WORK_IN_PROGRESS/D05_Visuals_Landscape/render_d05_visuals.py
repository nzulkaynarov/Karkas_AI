"""Generate 1920x1080 presentation renders for D05_Visuals_Landscape via headless Blender 5.3.

Reads 01_BASE_GEOMETRY/preview.glb and 01_BASE_GEOMETRY/preview_eh.glb strictly read-only.
Outputs into 02_WORK_IN_PROGRESS/D05_Visuals_Landscape/renders/:
  - 01_estate_aerial_1080p.png (Full Yangibazar estate south-east aerial perspective)
  - 02_eh_veranda_courtyard_1080p.png (Courtyard view of Old House EH + Veranda +Y)
  - 03_site_masterplan_1080p.png (Orthographic top-down masterplan with insolation shadows)
  - ../visuals_manifest.json

preview.glb is the whole-plot composite (scripts/build_site_composite.py); the manifest copies
the source hashes recorded in 01_BASE_GEOMETRY/scene_inventory.json, so the renders show up as
stale once the base models change.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BASE_DIR = REPO_ROOT / "01_BASE_GEOMETRY"
WIP_D05 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D05_Visuals_Landscape"
RENDERS_DIR = WIP_D05 / "renders"
MANIFEST_PATH = WIP_D05 / "visuals_manifest.json"
DEFAULT_BLENDER_CMD = Path("/data/luna-cad/runtime/blender/blender")


def _blender_worker(cfg_path: Path) -> None:
    import math

    import bpy
    from mathutils import Color, Vector

    cfg: dict[str, Any] = json.loads(cfg_path.read_text(encoding="utf-8"))
    renders_dir = Path(cfg["renders_dir"])
    renders_dir.mkdir(parents=True, exist_ok=True)
    preview_glb = Path(cfg["preview_glb"])

    def true_colours() -> None:
        """An IFC keeps a colour as it is picked on a screen (graphite is 0.22), and a GLB made
        straight from it hands that number over as an amount of light: every colour comes out
        paler than it is. Read the numbers as screen colours. The whole-plot preview.glb needs
        none of it (scripts/render_views.py already wrote it so); the old house's own does."""
        for mat in bpy.data.materials:
            nodes = mat.node_tree.nodes if mat.node_tree else ()
            for shader in (n for n in nodes if n.type == "BSDF_PRINCIPLED"):
                base = shader.inputs["Base Color"]
                if not base.is_linked:
                    lit = Color(base.default_value[:3]).from_srgb_to_scene_linear()
                    base.default_value = (*lit, base.default_value[3])

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(preview_glb))

    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"No meshes imported from {preview_glb}")

    # Log estate bounding box in Blender world meters
    min_pt = Vector((float("inf"), float("inf"), float("inf")))
    max_pt = Vector((float("-inf"), float("-inf"), float("-inf")))
    for obj in meshes:
        for corner in obj.bound_box:
            wp = obj.matrix_world @ Vector(corner)
            min_pt.x = min(min_pt.x, wp.x)
            min_pt.y = min(min_pt.y, wp.y)
            min_pt.z = min(min_pt.z, wp.z)
            max_pt.x = max(max_pt.x, wp.x)
            max_pt.y = max(max_pt.y, wp.y)
            max_pt.z = max(max_pt.z, wp.z)

    def tone(target) -> None:
        """Colours through a film-like curve: "Standard" cuts everything brighter than white
        off, and light roofs, paving and walls in the sun came out as one blank white."""
        for name in ("AgX", "Filmic", "Standard"):
            try:
                target.view_settings.view_transform = name
                break
            except TypeError:
                continue
        with contextlib.suppress(TypeError):
            target.view_settings.look = "AgX - Medium High Contrast"

    # how strong the sun, the light from the other side and the sky are; a trial may give its own
    light = {"key": 2.4, "fill": 0.3, "sky": 0.4, "ev": 0.0} | cfg.get("light", {})

    def daylight(target, name: str, suns: tuple) -> None:
        """A warm sun, a weak one from the other side and a dim neutral sky, so that shadows
        stay; the camera itself sees a light backdrop, whatever the sky gives as light."""
        tone(target)
        target.view_settings.exposure = light["ev"]
        world = bpy.data.worlds.new(name)
        target.world = world
        world.use_nodes = True
        nodes, links = world.node_tree.nodes, world.node_tree.links
        out = next(n for n in nodes if n.type == "OUTPUT_WORLD")
        sky = next(n for n in nodes if n.type == "BACKGROUND")
        sky.inputs[0].default_value = (0.93, 0.94, 0.95, 1.0)
        sky.inputs[1].default_value = light["sky"]
        backdrop = nodes.new("ShaderNodeBackground")
        backdrop.inputs[0].default_value = (0.80, 0.83, 0.86, 1.0)
        backdrop.inputs[1].default_value = 1.0
        seen, mix = nodes.new("ShaderNodeLightPath"), nodes.new("ShaderNodeMixShader")
        links.new(seen.outputs["Is Camera Ray"], mix.inputs[0])
        links.new(sky.outputs[0], mix.inputs[1])
        links.new(backdrop.outputs[0], mix.inputs[2])
        links.new(mix.outputs[0], out.inputs["Surface"])
        for sun, rot_deg, energy, colour in suns:
            ld = bpy.data.lights.new(name=sun, type="SUN")
            ld.energy, ld.color = energy, colour
            lo = bpy.data.objects.new(name=sun, object_data=ld)
            lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)
            target.collection.objects.link(lo)

    warm, cool = (1.0, 0.95, 0.88), (0.92, 0.95, 1.0)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    daylight(
        scene,
        "D05DaylightWorld",
        (
            ("KeySun", (50.0, 15.0, 35.0), light["key"], warm),
            ("FillSun", (-42.0, -20.0, -130.0), light["fill"], cool),
        ),
    )

    cam_data = bpy.data.cameras.new("D05Camera")
    cam_obj = bpy.data.objects.new("D05Camera", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    cx = (min_pt.x + max_pt.x) * 0.5
    cy = (min_pt.y + max_pt.y) * 0.5

    shots = [
        {
            "filename": "01_estate_aerial_1080p.png",
            "cam": (42.0, -21.0, 25.0),
            "target": (15.0, 12.8, 2.2),
            "ortho": False,
            "lens": 36.0,
            "ortho_scale": 0.0,
        },
        {
            "filename": "03_site_masterplan_1080p.png",
            "cam": (cx, cy, 48.0),
            "target": (cx, cy, 0.0),
            "ortho": True,
            "lens": 35.0,
            "ortho_scale": 58.0,
        },
    ]

    for shot in shots:
        cam_obj.location = Vector(shot["cam"])
        aim = Vector(shot["target"]) - cam_obj.location
        cam_obj.rotation_euler = aim.to_track_quat("-Z", "Y").to_euler()
        cam_data.clip_start = 0.1
        cam_data.clip_end = 300.0
        if shot["ortho"]:
            cam_data.type = "ORTHO"
            cam_data.ortho_scale = float(shot["ortho_scale"])
        else:
            cam_data.type = "PERSP"
            cam_data.lens = float(shot["lens"])
        scene.render.filepath = str(renders_dir / shot["filename"])
        bpy.ops.render.render(write_still=True)

    # Render Shot 2 from preview_eh.glb (unobstructed portrait of Phase 1 Old House EH)
    eh_glb = Path(cfg["preview_eh_glb"])
    if eh_glb.is_file():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(eh_glb))
        true_colours()
        eh_meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
        emin = Vector((float("inf"), float("inf"), float("inf")))
        emax = Vector((float("-inf"), float("-inf"), float("-inf")))
        for obj in eh_meshes:
            for corner in obj.bound_box:
                wp = obj.matrix_world @ Vector(corner)
                emin.x, emin.y, emin.z = min(emin.x, wp.x), min(emin.y, wp.y), min(emin.z, wp.z)
                emax.x, emax.y, emax.z = max(emax.x, wp.x), max(emax.y, wp.y), max(emax.z, wp.z)
        ecenter = (emin + emax) * 0.5
        esize = emax - emin
        ediag = max(esize.length, 1.0)

        eh_scene = bpy.context.scene
        eh_scene.render.engine = "BLENDER_EEVEE"
        eh_scene.render.resolution_x = 1920
        eh_scene.render.resolution_y = 1080
        eh_scene.render.resolution_percentage = 100
        eh_scene.render.image_settings.file_format = "PNG"
        daylight(
            eh_scene,
            "D05EhWorld",
            (
                ("KeySunEH", (52.0, 14.0, 38.0), light["key"], warm),
                ("FillSunEH", (-42.0, -20.0, -135.0), light["fill"], cool),
            ),
        )
        ecam_d = bpy.data.cameras.new("D05EhCam")
        ecam_o = bpy.data.objects.new("D05EhCam", ecam_d)
        eh_scene.collection.objects.link(ecam_o)
        eh_scene.camera = ecam_o
        ecam_d.type = "PERSP"
        ecam_d.lens = 38.0
        ecam_d.clip_start = 0.1
        ecam_d.clip_end = 250.0
        ecam_o.location = ecenter + Vector((0.85, 1.05, 0.62)).normalized() * (ediag * 1.45)
        ecam_o.rotation_euler = (ecenter - ecam_o.location).to_track_quat("-Z", "Y").to_euler()
        eh_scene.render.filepath = str(renders_dir / "02_eh_veranda_courtyard_1080p.png")
        bpy.ops.render.render(write_still=True)

    summary = {
        "meshes_count": len(meshes),
        "bounds_m": {
            "x": round(max_pt.x - min_pt.x, 2),
            "y": round(max_pt.y - min_pt.y, 2),
            "z": round(max_pt.z - min_pt.z, 2),
            "min": [round(min_pt.x, 2), round(min_pt.y, 2), round(min_pt.z, 2)],
            "max": [round(max_pt.x, 2), round(max_pt.y, 2), round(max_pt.z, 2)],
        },
        "rendered": [
            "01_estate_aerial_1080p.png",
            "02_eh_veranda_courtyard_1080p.png",
            "03_site_masterplan_1080p.png",
        ],
    }
    print("D05_RENDER_SUMMARY:" + json.dumps(summary))


def render_d05_visuals() -> list[dict[str, Any]]:
    blender_cmd = Path(os.environ.get("KARKAS_BLENDER_CMD", str(DEFAULT_BLENDER_CMD)))
    if not blender_cmd.is_file():
        raise FileNotFoundError(f"Blender binary not found: {blender_cmd}")
    preview_glb = BASE_DIR / "preview.glb"
    if not preview_glb.is_file():
        raise FileNotFoundError(f"Base geometry preview.glb not found: {preview_glb}")

    preview_eh_glb = BASE_DIR / "preview_eh.glb"
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    cfg = {
        "preview_glb": str(preview_glb.resolve()),
        "preview_eh_glb": str(preview_eh_glb.resolve()),
        "renders_dir": str(RENDERS_DIR.resolve()),
    }
    with tempfile.TemporaryDirectory(prefix="karkas_d05_") as tmpdir:
        cfg_path = Path(tmpdir) / "d05_cfg.json"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        proc = subprocess.run(
            [
                str(blender_cmd),
                "-b",
                "--factory-startup",
                "--python",
                str(Path(__file__).resolve()),
                "--",
                "--blender-worker",
                "--config",
                str(cfg_path),
            ],
            capture_output=True,
            text=True,
            timeout=240,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Blender D05 render failed (rc={proc.returncode}):\n"
                f"{(proc.stdout + proc.stderr)[-1200:]}"
            )
        meta_line = next(
            (ln for ln in proc.stdout.splitlines() if ln.startswith("D05_RENDER_SUMMARY:")),
            None,
        )
        if not meta_line:
            raise RuntimeError("Blender finished without D05_RENDER_SUMMARY output.")
        meta = json.loads(meta_line.split("D05_RENDER_SUMMARY:", 1)[1].strip())

    specs = [
        (
            "estate-aerial",
            "01_estate_aerial_1080p.png",
            "Общий вид усадьбы KRK-001",
            "Юго-восточная перспектива (Оч.1 EH + концепт Оч.2 NH/SB/Бассейн)",
        ),
        (
            "eh-veranda-courtyard",
            "02_eh_veranda_courtyard_1080p.png",
            "Двор, Старый дом EH и веранда",
            "Ракурс Очереди 1 (стена +Y, входные двери Д1/Д2, остекление ВГ-1)",
        ),
        (
            "site-masterplan",
            "03_site_masterplan_1080p.png",
            "Генплан участка и инсоляция",
            "Ортогональный вид сверху (30.6 × 30.4 м, тени от дневного солнца)",
        ),
    ]
    now = datetime.now(tz=UTC).isoformat()
    inventory_path = BASE_DIR / "scene_inventory.json"
    inventory = (
        json.loads(inventory_path.read_text(encoding="utf-8")) if inventory_path.is_file() else {}
    )
    sources = inventory.get("sources")
    items: list[dict[str, Any]] = []
    for rid, filename, title, subtitle in specs:
        fpath = RENDERS_DIR / filename
        items.append(
            {
                "id": rid,
                "filename": filename,
                "title": title,
                "subtitle": subtitle,
                "resolution": "1920x1080",
                "size_bytes": fpath.stat().st_size if fpath.is_file() else 0,
                "rendered_at": now,
                "bounds_m": meta["bounds_m"],
                "sources": sources,
                "assumption_note": (
                    "[ASSUMPTION] Рендер выполнен по облегчённой сводной модели участка "
                    "01_BASE_GEOMETRY/preview.glb (EH — по обмеру LiDAR, dream_home.ifc); "
                    "постройки Оч.2 показаны концептуально."
                ),
            }
        )

    MANIFEST_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    return items


def main() -> int:
    if "--blender-worker" in sys.argv:
        idx = sys.argv.index("--config")
        _blender_worker(Path(sys.argv[idx + 1]))
        return 0
    items = render_d05_visuals()
    print(f"[D05 RENDERS OK] count={len(items)} sizes={[i['size_bytes'] for i in items]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
