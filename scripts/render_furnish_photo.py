"""Render a realistic photo of the furnish scene in headless Blender.

Run by the Karkas Desk photo job (services/photo_render.py):

    blender -b --factory-startup --python scripts/render_furnish_photo.py -- \
        scene.glb camera.json out.png --quality fast

Inputs come from the furnish page: `scene.glb` is the Pascal editor export of the scene as
shown (house, furniture, site context), `camera.json` the camera of the shot as three.js
holds it (Y-up: position, quaternion x/y/z/w, vertical fov in degrees, resolution), plus what
the page hides: `hidden_ids` (editor node ids; the export stamps each node's `extras.pascalId`,
which Blender keeps as a custom property) and `section` (the editor's section plane).

Quality presets (render settings, not project rules; override with flags):
- fast: EEVEE with ray tracing on the GPU (RX 580 via Mesa), seconds per frame;
- high: Cycles path tracing on the CPU with OpenImageDenoise, minutes per frame.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time

import bpy  # type: ignore[import-not-found]
from mathutils import Matrix, Quaternion, Vector  # type: ignore[import-not-found]

PRESETS = {
    "fast": {"engine": "BLENDER_EEVEE", "samples": 64},
    "high": {"engine": "CYCLES", "samples": 128},
}

# Daylight balance: sky fill, sun strength (W/m²) and exposure, tuned on the EH scene in AgX.
SKY_STRENGTH = 0.12
SUN_ENERGY = 4.0
EXPOSURE = 0.0
# Ground beyond the plot to the horizon (the scene's own ground ends at the site outline).
GROUND_COLOR = (0.32, 0.34, 0.28, 1.0)
GROUND_SIZE_M = 4000.0

# glTF is Y-up, Blender Z-up: the importer maps (x, y, z) to (x, -z, y), a +90° turn about X.
Y_UP_TO_Z_UP = Matrix.Rotation(math.radians(90.0), 4, "X")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scene", help="scene GLB exported by the furnish page")
    parser.add_argument("camera", help="camera JSON (three.js, Y-up)")
    parser.add_argument("out", help="output PNG path")
    parser.add_argument("--quality", choices=sorted(PRESETS), default="fast")
    parser.add_argument("--samples", type=int, help="override the preset sample count")
    parser.add_argument("--sun-elevation", type=float, default=45.0, help="degrees above horizon")
    parser.add_argument(
        "--sun-azimuth", type=float, default=200.0, help="degrees clockwise from model +Y"
    )
    return parser.parse_args(argv)


def setup_world(scene: bpy.types.Scene, elevation: float, azimuth: float) -> None:
    """Physical sky with a matching sun lamp, so light through the windows has a direction."""
    world = bpy.data.worlds.new("Sky")
    world.use_nodes = True
    tree = world.node_tree
    background = next(n for n in tree.nodes if n.type == "BACKGROUND")
    sky = tree.nodes.new("ShaderNodeTexSky")
    try:
        sky.sky_type = "MULTIPLE_SCATTERING"
    except TypeError:
        sky.sky_type = next(
            i.identifier
            for i in sky.bl_rna.properties["sky_type"].enum_items
            if "NISHITA" in i.identifier
        )
    if hasattr(sky, "sun_disc"):
        sky.sun_disc = False  # the sun lamp below lights the scene; a disc would light it twice
    sky.sun_elevation = math.radians(elevation)
    sky.sun_rotation = math.radians(azimuth)
    tree.links.new(sky.outputs[0], background.inputs[0])
    background.inputs[1].default_value = SKY_STRENGTH
    scene.world = world

    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sun.data.energy = SUN_ENERGY
    sun.data.angle = math.radians(0.6)
    # Light travels from the sun: tilt down from the zenith, then turn to the azimuth.
    sun.rotation_euler = (math.radians(90.0 - elevation), 0.0, math.radians(-azimuth) + math.pi)
    scene.collection.objects.link(sun)


def add_ground(scene: bpy.types.Scene) -> None:
    """A plain ground plane just under the scene's own, out to the horizon."""
    bpy.ops.mesh.primitive_plane_add(size=GROUND_SIZE_M, location=(0.0, 0.0, -0.02))
    plane = bpy.context.active_object
    plane.name = "HorizonGround"
    material = bpy.data.materials.new("HorizonGround")
    material.use_nodes = True
    bsdf = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = GROUND_COLOR
    bsdf.inputs["Roughness"].default_value = 0.95
    plane.data.materials.append(material)


def setup_camera(scene: bpy.types.Scene, data: dict) -> None:
    cam = bpy.data.objects.new("PhotoCamera", bpy.data.cameras.new("PhotoCamera"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    position = Vector(data["position"])
    qx, qy, qz, qw = data.get("quaternion") or (0.0, 0.0, 0.0, 1.0)
    # three.js and Blender cameras both look down local -Z with +Y up: only the world turns.
    world = Matrix.Translation(position) @ Quaternion((qw, qx, qy, qz)).to_matrix().to_4x4()
    cam.matrix_world = Y_UP_TO_Z_UP @ world
    cam.data.sensor_fit = "VERTICAL"
    cam.data.angle = math.radians(float(data.get("fov") or 50.0))
    cam.data.clip_start = 0.05
    cam.data.clip_end = 500.0
    resolution = data.get("resolution") or {"w": 1920, "h": 1080}
    scene.render.resolution_x = int(resolution["w"])
    scene.render.resolution_y = int(resolution["h"])
    scene.render.resolution_percentage = 100


def setup_engine(scene: bpy.types.Scene, engine: str, samples: int) -> None:
    scene.render.engine = engine
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = EXPOSURE
    scene.render.image_settings.file_format = "PNG"
    if engine == "CYCLES":
        scene.cycles.device = "CPU"
        scene.cycles.samples = samples
        scene.cycles.use_denoising = True
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.max_bounces = 8
    else:
        eevee = scene.eevee
        eevee.taa_render_samples = samples
        for flag in ("use_raytracing", "use_shadows"):
            if hasattr(eevee, flag):
                setattr(eevee, flag, True)
        if hasattr(eevee, "ray_tracing_method"):
            eevee.ray_tracing_method = "SCREEN"
        if hasattr(eevee, "use_fast_gi"):
            eevee.use_fast_gi = True


def hide_nodes(scene: bpy.types.Scene, hidden_ids: list[str]) -> int:
    """Leave out of the render the nodes the page hides (by layer), with everything under them."""
    wanted = set(hidden_ids)
    count = 0
    for obj in scene.objects:
        if obj.get("pascalId") in wanted:
            for part in (obj, *obj.children_recursive):
                part.hide_render = True
            count += 1
    return count


# Editor (glTF, Y-up) axis -> (Blender axis index, sign) after the importer's Y-up -> Z-up turn.
_SECTION_AXES = {"x": (0, 1.0), "y": (2, 1.0), "z": (1, -1.0)}


def cut_section(scene: bpy.types.Scene, section: dict) -> int:
    """The editor's section plane: keep the side below `position` (above when flipped)."""
    import bmesh  # type: ignore[import-not-found]

    index, sign = _SECTION_AXES[section["axis"]]
    normal = Vector((0.0, 0.0, 0.0))
    normal[index] = sign * (-1.0 if section.get("flipped") else 1.0)
    point = Vector((0.0, 0.0, 0.0))
    point[index] = sign * float(section["position"])
    cut = 0
    for obj in scene.objects:
        if obj.type != "MESH" or obj.hide_render:
            continue
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        inverse = obj.matrix_world.inverted()
        local_point = inverse @ point
        # a plane normal goes world -> local with the transpose of the 3x3 part
        local_normal = (obj.matrix_world.to_3x3().transposed() @ normal).normalized()
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        geom = [*bm.verts, *bm.edges, *bm.faces]
        bmesh.ops.bisect_plane(
            bm, geom=geom, plane_co=local_point, plane_no=local_normal, clear_outer=True
        )
        bm.to_mesh(obj.data)
        bm.free()
        cut += 1
    return cut


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    args = parse_args(argv)
    preset = PRESETS[args.quality]
    with open(args.camera, encoding="utf-8") as fh:
        camera = json.load(fh)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    started = time.time()
    bpy.ops.import_scene.gltf(filepath=args.scene)
    scene = bpy.context.scene
    hidden = hide_nodes(scene, camera.get("hidden_ids") or [])
    if camera.get("section"):
        cut_section(scene, camera["section"])
    setup_world(scene, args.sun_elevation, args.sun_azimuth)
    add_ground(scene)
    setup_camera(scene, camera)
    setup_engine(scene, preset["engine"], args.samples or preset["samples"])
    scene.render.filepath = args.out
    loaded = time.time()
    bpy.ops.render.render(write_still=True)
    print(
        "PHOTO_RESULT "
        + json.dumps(
            {
                "engine": preset["engine"],
                "samples": args.samples or preset["samples"],
                "load_seconds": round(loaded - started, 1),
                "render_seconds": round(time.time() - loaded, 1),
                "objects": len(scene.objects),
                "hidden_nodes": hidden,
            }
        )
    )


if __name__ == "__main__":
    main()
