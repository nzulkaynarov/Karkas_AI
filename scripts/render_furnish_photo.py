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
# What the sky casts on things. A clear sky alone is deep blue; outdoors the sun and the light
# bounced off the ground balance it, and a camera sets its white to the rest. The renderer has
# little of that bounce, so the light the sky casts is taken nearly neutral, or white walls
# come out blue. The sky seen in the picture keeps its colour.
SKY_LIGHT_SATURATION = 0.12
# Inside a room (a ceiling over the camera): the lamps are on, neutral white.
CEILING_WITHIN_M = 6.0
LAMP_POWER_W = 70.0
LAMP_COLOR = (1.0, 0.87, 0.72)
INTERIOR_EXPOSURE = 0.6
INTERIOR_WHITE_K = 5600.0
PROBE_MARGIN_M = 0.6
PROBE_STEP_M = 0.6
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
    background.inputs[1].default_value = SKY_STRENGTH
    # The camera sees the sky as it is; everything else is lit by its nearly neutral copy.
    neutral = tree.nodes.new("ShaderNodeHueSaturation")
    neutral.inputs["Saturation"].default_value = SKY_LIGHT_SATURATION
    tree.links.new(sky.outputs[0], neutral.inputs["Color"])
    rays = tree.nodes.new("ShaderNodeLightPath")
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    colors = [i for i in mix.inputs if i.type == "RGBA"]
    tree.links.new(rays.outputs["Is Camera Ray"], mix.inputs[0])
    tree.links.new(neutral.outputs[0], colors[0])
    tree.links.new(sky.outputs[0], colors[1])
    tree.links.new(next(o for o in mix.outputs if o.type == "RGBA"), background.inputs[0])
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


def ceiling_over(scene: bpy.types.Scene) -> bool:
    """Whether the camera stands in a room: something is overhead, within a storey or two."""
    bpy.context.view_layer.update()
    eye = scene.camera.matrix_world.translation
    hit, *_ = scene.ray_cast(
        bpy.context.evaluated_depsgraph_get(),
        eye,
        Vector((0.0, 0.0, 1.0)),
        distance=CEILING_WITHIN_M,
    )
    return bool(hit)


def _glows(obj: bpy.types.Object) -> bool:
    for slot in obj.material_slots:
        if slot.material is None or slot.material.node_tree is None:
            continue
        for node in slot.material.node_tree.nodes:
            if (
                node.type == "BSDF_PRINCIPLED"
                and node.inputs["Emission Strength"].default_value
                and any(c > 0.01 for c in node.inputs["Emission Color"].default_value[:3])
            ):
                return True
    return False


def light_lamps(scene: bpy.types.Scene) -> int:
    """Give every glowing lens a lamp under it: the editor's export carries no lights."""
    count = 0
    for obj in list(scene.objects):
        if obj.type != "MESH" or obj.hide_render or not _glows(obj):
            continue
        corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
        low = min(c.z for c in corners)
        centre = sum(corners, Vector()) / 8
        # A dome lamp shines all round, up the walls and along the ceiling too.
        data = bpy.data.lights.new(f"Lamp {obj.name}", "POINT")
        width = max(c.x for c in corners) - min(c.x for c in corners)
        data.shadow_soft_size = max(0.05, min(0.2, width / 2))
        # LAMP_POWER_W is a dome lamp of a room; a spot or a head of a track gives a part
        # of it, by the size of its lens, so a ceiling of many small lamps is not blown out.
        reach = max(width, max(c.y for c in corners) - min(c.y for c in corners))
        data.energy = LAMP_POWER_W * min(1.0, max(0.15, reach / 0.4))
        data.color = LAMP_COLOR
        lamp = bpy.data.objects.new(data.name, data)
        lamp.location = (centre.x, centre.y, low - data.shadow_soft_size - 0.02)
        scene.collection.objects.link(lamp)
        count += 1
    return count


def balance_interior(scene: bpy.types.Scene) -> None:
    """Expose for the room and set the white to its light, as a camera indoors does."""
    view = scene.view_settings
    view.exposure = INTERIOR_EXPOSURE
    if hasattr(view, "use_white_balance"):
        view.use_white_balance = True
        view.white_balance_temperature = INTERIOR_WHITE_K


def bake_room_light(scene: bpy.types.Scene) -> bool:
    """EEVEE lights a closed room with the open sky unless the house has its own light probes:
    bake a grid of them over the storey the camera stands in."""
    eye = scene.camera.matrix_world.translation
    boxes = [
        obj.matrix_world @ Vector(corner)
        for obj in scene.objects
        if obj.get("kind") in {"wall", "ceiling"} and obj.type == "MESH"
        for corner in obj.bound_box
    ]
    if not boxes:
        return False
    low = Vector([min(b[i] for b in boxes) - PROBE_MARGIN_M for i in range(3)])
    high = Vector([max(b[i] for b in boxes) + PROBE_MARGIN_M for i in range(3)])
    if not all(low[i] <= eye[i] <= high[i] for i in range(3)):
        return False
    size = high - low
    bpy.ops.object.lightprobe_add(type="VOLUME", location=(low + high) / 2)
    probe = bpy.context.active_object
    probe.scale = size / 2
    data = probe.data
    data.resolution_x, data.resolution_y, data.resolution_z = (
        max(4, min(64, round(side / PROBE_STEP_M))) for side in size
    )
    bpy.context.view_layer.update()
    return "FINISHED" in bpy.ops.object.lightprobe_cache_bake(subset="ACTIVE")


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
        if hasattr(eevee, "shadow_pool_size"):
            eevee.shadow_pool_size = "1024"  # the plot's planting overflows the default pool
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
    interior = ceiling_over(scene)
    lamps = 0
    if interior:
        lamps = light_lamps(scene)
        balance_interior(scene)
        if preset["engine"] != "CYCLES":
            bake_room_light(scene)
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
                "interior": interior,
                "lamps": lamps,
            }
        )
    )


if __name__ == "__main__":
    main()
