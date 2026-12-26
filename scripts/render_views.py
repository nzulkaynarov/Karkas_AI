"""Render 4 Closed-Loop views (front, top, side, iso) and preview.glb via Blender.

Can be invoked as a normal Python CLI (which spawns headless Blender) or run
directly inside Blender with `--blender-worker --config <path.json>`.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_BLENDER_CMD = Path("/data/luna-cad/runtime/blender/blender")


def _run_blender_worker(config_path: Path) -> None:
    """Execute inside Blender's embedded Python runtime."""
    import bpy
    from mathutils import Color, Vector

    cfg: dict[str, Any] = json.loads(config_path.read_text(encoding="utf-8"))
    input_path = Path(cfg["input_path"])
    output_dir = Path(cfg["output_dir"])
    views_dir = Path(cfg["views_dir"])
    source_unit = cfg.get("source_unit", "mm")
    export_glb_path = Path(cfg["preview_glb"]) if cfg.get("preview_glb") else None
    export_obj_mm_path = Path(cfg["export_obj_mm"]) if cfg.get("export_obj_mm") else None
    resolution = tuple(cfg.get("resolution", [1200, 900]))

    bpy.ops.wm.read_factory_settings(use_empty=True)

    ext = input_path.suffix.lower()
    if ext in {".glb", ".gltf"}:
        bpy.ops.import_scene.gltf(filepath=str(input_path))
    elif ext == ".dae":
        bpy.ops.wm.collada_import(filepath=str(input_path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(input_path))
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=str(input_path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(input_path))
    else:
        raise ValueError(f"Unsupported mesh/scene format for Blender: {ext}")

    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"No mesh objects imported from {input_path}")

    if cfg.get("screen_colours"):
        # An IFC keeps a colour as it is picked on a screen (graphite is 0.22) and its GLB hands
        # the number over as an amount of light, so every colour came out paler than it is.
        # Read the numbers as screen colours: the views and the preview then show the model's own.
        for mat in bpy.data.materials:
            nodes = mat.node_tree.nodes if mat.node_tree else ()
            for shader in (n for n in nodes if n.type == "BSDF_PRINCIPLED"):
                base = shader.inputs["Base Color"]
                if not base.is_linked:
                    lit = Color(base.default_value[:3]).from_srgb_to_scene_linear()
                    base.default_value = (*lit, base.default_value[3])

    # Compute raw bounding box before scaling
    raw_min = Vector((float("inf"), float("inf"), float("inf")))
    raw_max = Vector((float("-inf"), float("-inf"), float("-inf")))
    for obj in meshes:
        for corner in obj.bound_box:
            world_pt = obj.matrix_world @ Vector(corner)
            raw_min.x = min(raw_min.x, world_pt.x)
            raw_min.y = min(raw_min.y, world_pt.y)
            raw_min.z = min(raw_min.z, world_pt.z)
            raw_max.x = max(raw_max.x, world_pt.x)
            raw_max.y = max(raw_max.y, world_pt.y)
            raw_max.z = max(raw_max.z, world_pt.z)

    raw_size = raw_max - raw_min
    scale_to_m = 1.0
    if source_unit == "mm" or (
        source_unit == "auto" and max(raw_size.x, raw_size.y, raw_size.z) > 200.0
    ):
        scale_to_m = 0.001

    if scale_to_m != 1.0:
        for obj in meshes:
            if obj.parent is None:
                obj.scale = (
                    obj.scale.x * scale_to_m,
                    obj.scale.y * scale_to_m,
                    obj.scale.z * scale_to_m,
                )
                obj.location = (
                    obj.location.x * scale_to_m,
                    obj.location.y * scale_to_m,
                    obj.location.z * scale_to_m,
                )
        bpy.context.view_layer.update()

    # Optional export in millimeters (e.g. GLB/FBX -> OBJ in mm for FreeCAD Z-up bridge)
    if export_obj_mm_path is not None:
        export_obj_mm_path.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.obj_export(
            filepath=str(export_obj_mm_path),
            global_scale=1000.0,
            forward_axis="Y",
            up_axis="Z",
            export_materials=False,
        )

    # Ensure every mesh has a readable material
    default_mat = bpy.data.materials.new("KarkasNeutral")
    default_mat.use_nodes = True
    bsdf = default_mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (0.86, 0.87, 0.89, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.68
    for obj in meshes:
        if len(obj.data.materials) == 0:
            obj.data.materials.append(default_mat)

    # Recompute normalized meter-space bounding box
    min_pt = Vector((float("inf"), float("inf"), float("inf")))
    max_pt = Vector((float("-inf"), float("-inf"), float("-inf")))
    for obj in meshes:
        for corner in obj.bound_box:
            world_pt = obj.matrix_world @ Vector(corner)
            min_pt.x = min(min_pt.x, world_pt.x)
            min_pt.y = min(min_pt.y, world_pt.y)
            min_pt.z = min(min_pt.z, world_pt.z)
            max_pt.x = max(max_pt.x, world_pt.x)
            max_pt.y = max(max_pt.y, world_pt.y)
            max_pt.z = max(max_pt.z, world_pt.z)

    center = (min_pt + max_pt) * 0.5
    size = max_pt - min_pt
    diag = max(size.length, 0.5)

    # Export normalized preview.glb in meters for web <model-viewer>
    if export_glb_path is not None:
        export_glb_path.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.object.select_all(action="DESELECT")
        for obj in meshes:
            obj.select_set(True)
        bpy.ops.export_scene.gltf(
            filepath=str(export_glb_path),
            export_format="GLB",
            use_selection=True,
        )

    # Setup studio lighting & world background
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = resolution[0]
    scene.render.resolution_y = resolution[1]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs[0].default_value = (0.94, 0.95, 0.96, 1.0)
        bg.inputs[1].default_value = 0.9

    def add_sun(name: str, rot_deg: tuple[float, float, float], energy: float) -> None:
        light_data = bpy.data.lights.new(name=name, type="SUN")
        light_data.energy = energy
        light_obj = bpy.data.objects.new(name=name, object_data=light_data)
        light_obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        scene.collection.objects.link(light_obj)

    add_sun("KeySun", (52.0, 12.0, 38.0), 2.8)
    add_sun("FillSun", (-45.0, -18.0, -135.0), 1.4)

    cam_data = bpy.data.cameras.new("VerificationCam")
    cam_obj = bpy.data.objects.new("VerificationCam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    views_dir.mkdir(parents=True, exist_ok=True)

    def aim_camera(direction: tuple[float, float, float], ortho: bool, span: float) -> None:
        vec = Vector(direction).normalized()
        cam_obj.location = center + vec * (diag * 2.5)
        aim_dir = (center - cam_obj.location).normalized()
        cam_obj.rotation_euler = aim_dir.to_track_quat("-Z", "Y").to_euler()
        cam_data.clip_start = 0.01
        cam_data.clip_end = max(200.0, diag * 20.0)
        if ortho:
            cam_data.type = "ORTHO"
            cam_data.ortho_scale = max(span * 1.22, 0.5)
        else:
            cam_data.type = "PERSP"
            cam_data.lens = 45.0
            cam_obj.location = center + vec * (diag * 1.65)
            aim_dir = (center - cam_obj.location).normalized()
            cam_obj.rotation_euler = aim_dir.to_track_quat("-Z", "Y").to_euler()

    view_specs = [
        ("front.png", (0.0, -1.0, 0.0), True, max(size.x, size.z)),
        ("top.png", (0.0, -0.001, 1.0), True, max(size.x, size.y)),
        ("side.png", (1.0, 0.0, 0.0), True, max(size.y, size.z)),
        ("iso.png", (0.85, -1.0, 0.72), False, diag),
    ]

    rendered_views: dict[str, str] = {}
    for filename, direction, ortho, span in view_specs:
        aim_camera(direction, ortho=ortho, span=span)
        target_png = views_dir / filename
        scene.render.filepath = str(target_png)
        bpy.ops.render.render(write_still=True)
        rendered_views[filename] = str(target_png)

    output_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "bounds_m": {
            "x": round(size.x, 4),
            "y": round(size.y, 4),
            "z": round(size.z, 4),
        },
        "bounds_mm": {
            "x": round(size.x * 1000.0, 1),
            "y": round(size.y * 1000.0, 1),
            "z": round(size.z * 1000.0, 1),
        },
        "meshes_count": len(meshes),
        "views": rendered_views,
        "preview_glb": str(export_glb_path) if export_glb_path else None,
    }
    print("BLENDER_RENDER_SUMMARY:", json.dumps(summary))


def render_model_views(
    input_path: Path,
    output_dir: Path,
    blender_cmd: Path | None = None,
    source_unit: str = "mm",
    preview_glb: Path | None = None,
    export_obj_mm: Path | None = None,
    timeout_seconds: int = 300,
    screen_colours: bool = False,
) -> dict[str, Any]:
    """Run Blender headless to render 4 views (front/top/side/iso) and optional GLB/OBJ.

    `screen_colours`: the input's colours are numbers picked on a screen (a GLB straight from
    an IFC), to be read as such for the views and the preview."""
    blender_bin = blender_cmd or Path(
        os.environ.get("KARKAS_BLENDER_CMD", str(DEFAULT_BLENDER_CMD))
    )
    if not blender_bin.is_file():
        raise FileNotFoundError(f"Blender binary not found: {blender_bin}")
    if not input_path.is_file():
        raise FileNotFoundError(f"Input 3D model not found: {input_path}")

    views_dir = output_dir / "views"
    cfg = {
        "input_path": str(input_path.resolve()),
        "output_dir": str(output_dir.resolve()),
        "views_dir": str(views_dir.resolve()),
        "source_unit": source_unit,
        "preview_glb": str(preview_glb.resolve()) if preview_glb else None,
        "export_obj_mm": str(export_obj_mm.resolve()) if export_obj_mm else None,
        "resolution": [1200, 900],
        "screen_colours": screen_colours,
    }

    with tempfile.TemporaryDirectory() as tmp_dir:
        cfg_path = Path(tmp_dir) / "render_cfg.json"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

        proc = subprocess.run(
            [
                str(blender_bin),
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
            timeout=timeout_seconds,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Blender render failed (code {proc.returncode}): "
                f"{(proc.stderr or proc.stdout).strip()[-800:]}"
            )

        for line in proc.stdout.splitlines():
            if line.startswith("BLENDER_RENDER_SUMMARY:"):
                payload = line.split("BLENDER_RENDER_SUMMARY:", 1)[1].strip()
                return json.loads(payload)

    raise RuntimeError("Blender finished without returning BLENDER_RENDER_SUMMARY.")


def _parse_cli_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render 4 Closed-Loop views and preview.glb via Blender.",
    )
    parser.add_argument("--input", required=True, type=Path, help="Input 3D model file.")
    parser.add_argument("--output-dir", required=True, type=Path, help="Target output directory.")
    parser.add_argument(
        "--source-unit",
        choices=("mm", "m", "auto"),
        default="mm",
        help="Unit scale of input model (default: mm).",
    )
    parser.add_argument(
        "--preview-glb",
        type=Path,
        default=None,
        help="Optional output path for normalized GLB preview.",
    )
    parser.add_argument(
        "--export-obj-mm",
        type=Path,
        default=None,
        help="Optional output path for millimeter-scaled OBJ mesh.",
    )
    return parser.parse_args(argv)


def main() -> int:
    if "--blender-worker" in sys.argv:
        idx = sys.argv.index("--config")
        cfg_path = Path(sys.argv[idx + 1])
        _run_blender_worker(cfg_path)
        return 0

    args = _parse_cli_args()
    preview_glb = args.preview_glb or (args.output_dir / "preview.glb")
    summary = render_model_views(
        input_path=args.input,
        output_dir=args.output_dir,
        source_unit=args.source_unit,
        preview_glb=preview_glb,
        export_obj_mm=args.export_obj_mm,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
