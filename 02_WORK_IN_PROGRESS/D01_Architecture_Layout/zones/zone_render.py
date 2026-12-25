"""Views of a zone draft in Blender: blender -b --factory-startup -P zone_render.py -- <zone.json> <out_dir> <what>

what: still names (west, north, inside) and/or `orbit` (frames for a fly-around), comma separated.
Add `fast` for the quick engine.
"""

from __future__ import annotations

import contextlib
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1 :]
zone = json.loads(Path(args[0]).read_text(encoding="utf-8"))
out = Path(args[1])
what = set(args[2].split(","))
FAST = "fast" in what
M = 0.001

# colour, roughness, metallic, glass
MATS = {
    "concrete": ((0.42, 0.41, 0.39), 0.85, 0.0, 0.0),
    "concrete_dark": ((0.10, 0.10, 0.10), 0.85, 0.0, 0.0),
    "stone_dark": ((0.032, 0.032, 0.035), 0.5, 0.0, 0.0),
    "dark_metal": ((0.03, 0.03, 0.033), 0.4, 0.9, 0.0),
    "membrane": ((0.20, 0.20, 0.20), 0.9, 0.0, 0.0),
    "sofa": ((0.55, 0.52, 0.47), 0.9, 0.0, 0.0),
    "plaster": ((0.80, 0.77, 0.71), 0.9, 0.0, 0.0),
    "plaster_in": ((0.86, 0.84, 0.80), 0.9, 0.0, 0.0),
    "cladding": ((0.36, 0.21, 0.11), 0.6, 0.0, 0.0),
    "wood_light": ((0.62, 0.44, 0.26), 0.6, 0.0, 0.0),
    "wood_floor": ((0.42, 0.28, 0.16), 0.5, 0.0, 0.0),
    "tile": ((0.36, 0.35, 0.33), 0.35, 0.0, 0.0),
    "roof": ((0.045, 0.048, 0.052), 0.45, 0.9, 0.0),
    "frame": ((0.04, 0.04, 0.045), 0.5, 0.6, 0.0),
    "door_steel": ((0.07, 0.075, 0.08), 0.5, 0.5, 0.0),
    "door_wood": ((0.50, 0.34, 0.20), 0.55, 0.0, 0.0),
    "glass": ((0.75, 0.85, 0.86), 0.03, 0.0, 1.0),
    "glass_frosted": ((0.85, 0.88, 0.88), 0.45, 0.0, 1.0),
    "glass_bronze": ((0.55, 0.42, 0.30), 0.05, 0.0, 1.0),
    "stove": ((0.03, 0.03, 0.03), 0.5, 0.7, 0.0),
    "stone": ((0.25, 0.24, 0.23), 0.9, 0.0, 0.0),
    "white": ((0.88, 0.88, 0.86), 0.25, 0.0, 0.0),
    "deck": ((0.50, 0.38, 0.25), 0.65, 0.0, 0.0),
    "lawn": ((0.10, 0.19, 0.04), 0.95, 0.0, 0.0),
    "paving": ((0.60, 0.56, 0.50), 0.7, 0.0, 0.0),
    "land": ((0.33, 0.31, 0.26), 0.95, 0.0, 0.0),
    "zone": ((0.78, 0.77, 0.74), 0.9, 0.0, 0.0),
    "fence": ((0.50, 0.47, 0.42), 0.9, 0.0, 0.0),
    "water": ((0.03, 0.22, 0.28), 0.03, 0.0, 0.0),
}


def material(key: str) -> bpy.types.Material:
    name = f"zone_{key}"
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    colour, rough, metal, glass = MATS[key]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (*colour, 1.0)
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metal
    if glass:
        shader.inputs["Transmission Weight"].default_value = 0.92
        shader.inputs["IOR"].default_value = 1.45
    if key == "stone_dark":
        # large slabs 1200 × 600 with a thin joint
        geometry = nodes.new("ShaderNodeNewGeometry")
        split = nodes.new("ShaderNodeSeparateXYZ")
        links.new(geometry.outputs["Position"], split.inputs[0])
        along = nodes.new("ShaderNodeMath")
        along.operation = "ADD"
        links.new(split.outputs["X"], along.inputs[0])
        links.new(split.outputs["Y"], along.inputs[1])
        joints = []
        for source, step in ((along.outputs[0], 1.2), (split.outputs["Z"], 0.6)):
            scale = nodes.new("ShaderNodeMath")
            scale.operation = "MULTIPLY"
            scale.inputs[1].default_value = 1.0 / step
            links.new(source, scale.inputs[0])
            saw = nodes.new("ShaderNodeMath")
            saw.operation = "FRACT"
            links.new(scale.outputs[0], saw.inputs[0])
            edge = nodes.new("ShaderNodeMath")
            edge.operation = "GREATER_THAN"
            edge.inputs[1].default_value = 0.012 if step > 1 else 0.02
            links.new(saw.outputs[0], edge.inputs[0])
            joints.append(edge)
        both = nodes.new("ShaderNodeMath")
        both.operation = "MULTIPLY"
        links.new(joints[0].outputs[0], both.inputs[0])
        links.new(joints[1].outputs[0], both.inputs[1])
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 1.5
        tone = nodes.new("ShaderNodeMix")
        tone.data_type = "RGBA"
        tone.inputs[6].default_value = (*(c * 0.75 for c in colour), 1.0)
        tone.inputs[7].default_value = (*(c * 1.35 for c in colour), 1.0)
        links.new(noise.outputs[0], tone.inputs[0])
        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs[6].default_value = (0.01, 0.01, 0.01, 1.0)
        links.new(both.outputs[0], mix.inputs[0])
        links.new(tone.outputs[2], mix.inputs[7])
        links.new(mix.outputs[2], shader.inputs["Base Color"])
    if key in ("cladding", "deck", "wood_light", "wood_floor"):
        # boards: a stripe along the wall every `step` metres, darker in the joint
        step = {"cladding": 0.09, "deck": 0.14, "wood_light": 0.10, "wood_floor": 0.13}[key]
        geometry = nodes.new("ShaderNodeNewGeometry")
        split = nodes.new("ShaderNodeSeparateXYZ")
        links.new(geometry.outputs["Position"], split.inputs[0])
        saw = nodes.new("ShaderNodeMath")
        saw.operation = "FRACT"
        scale = nodes.new("ShaderNodeMath")
        scale.operation = "MULTIPLY"
        scale.inputs[1].default_value = 1.0 / step
        links.new(split.outputs["Y"], scale.inputs[0])
        links.new(scale.outputs[0], saw.inputs[0])
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (*(c * 0.25 for c in colour), 1.0)
        ramp.color_ramp.elements[1].position = 0.12
        ramp.color_ramp.elements[1].color = (*colour, 1.0)
        links.new(saw.outputs[0], ramp.inputs[0])
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 3.0
        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs[0].default_value = 0.35
        links.new(ramp.outputs[0], mix.inputs[6])
        links.new(noise.outputs[0], mix.inputs[7])
        links.new(mix.outputs[2], shader.inputs["Base Color"])
    return mat


def solid(
    name: str, poly: list[list[float]], y0: float, y1: float, mat: str, axis: str = "y"
) -> bpy.types.Object:
    n = len(poly)
    if axis == "z":
        verts = [(x * M, y * M, y0 * M) for x, y in poly] + [
            (x * M, y * M, y1 * M) for x, y in poly
        ]
    else:
        verts = [(x * M, y0 * M, z * M) for x, z in poly] + [
            (x * M, y1 * M, z * M) for x, z in poly
        ]
    faces = [tuple(range(n)), tuple(range(n, 2 * n))]
    faces += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(material(mat))
    bpy.context.scene.collection.objects.link(obj)
    return obj


def block(
    name: str, lo: tuple[float, float, float], hi: tuple[float, float, float], mat: str
) -> bpy.types.Object:
    return solid(
        name, [[lo[0], lo[2]], [hi[0], lo[2]], [hi[0], hi[2]], [lo[0], hi[2]]], lo[1], hi[1], mat
    )


for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
scene = bpy.context.scene
lid = []  # what is taken off to look inside
for p in zone["parts"]:
    obj = solid(p["element"], p["poly"], p["y0"], p["y1"], p["mat"], p.get("axis", "y"))
    if p["group"] in ("Крыша", "Потолок"):
        lid.append(obj)

# what stands around, as the owner marked it: plain platforms up to the house floor
block("land beyond the fence", (-200000, -200000, -60), (230000, 230000, -20), "land")
block("lawn", (100, -2000, -20), (30000, 28000, 0), "lawn")
block("pool zone", (16140, 16800, 0), (24140, 24800, 500), "paving")
block("pool, shown for scale only", (18140, 18300, 500), (22140, 23300, 506), "water")
block("summer kitchen zone", (16140, 24800, 0), (24140, 27700, 500), "paving")
block("podium zone", (18125, 10408, 0), (28940, 16800, 500), "paving")
block("new house zone", (6250, 16800, 11), (15274, 24800, 3813), "zone")
block("fence east", (29800, 0, 0), (29900, 28000, 2500), "fence")
block("fence north", (100, 27900, 0), (29900, 28000, 2500), "fence")

# light: a warm sun from the south-west and a neutral sky, so nothing turns blue
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy = float(next((a.split("=")[1] for a in what if a.startswith("sun=")), "3.5"))
sun.data.angle = math.radians(1.5)
sun.data.color = (1.0, 0.95, 0.88)
sun.rotation_euler = (math.radians(52), 0.0, math.radians(-125))
scene.collection.objects.link(sun)
world = bpy.data.worlds.new("sky")
world.use_nodes = True
back = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
sky = world.node_tree.nodes.new("ShaderNodeTexSky")
kinds = [i.identifier for i in sky.bl_rna.properties["sky_type"].enum_items]
sky.sky_type = next(
    k for k in ("MULTIPLE_SCATTERING", "NISHITA", "HOSEK_WILKIE", kinds[0]) if k in kinds
)
for key, value in (
    ("sun_elevation", math.radians(38)),
    ("sun_rotation", math.radians(215)),
    ("sun_disc", False),
):
    if hasattr(sky, key):
        setattr(sky, key, value)
world.node_tree.links.new(sky.outputs[0], back.inputs["Color"])
back.inputs["Strength"].default_value = float(
    next((a.split("=")[1] for a in what if a.startswith("sky=")), "0.25")
)
scene.world = world

for name in ("AgX", "Filmic", "Standard"):
    try:
        scene.view_settings.view_transform = name
        break
    except TypeError:
        continue
with contextlib.suppress(TypeError):
    scene.view_settings.look = "AgX - Medium High Contrast"
scene.view_settings.exposure = float(
    next((a.split("=")[1] for a in what if a.startswith("ev=")), "0")
)
if hasattr(scene.view_settings, "use_white_balance"):  # the sky's blue is taken out of the picture
    scene.view_settings.use_white_balance = True
    scene.view_settings.white_balance_temperature = float(
        next((a.split("=")[1] for a in what if a.startswith("wb=")), "8600")
    )

x0, y0 = zone["origin"]
w, length = zone["size"]
centre = Vector(((x0 + w / 2) * M, (y0 + length / 2) * M, 1.9))


def camera(name: str, at: tuple[float, float, float], to: Vector, lens: float) -> bpy.types.Object:
    cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    cam.data.lens = lens
    cam.data.clip_end = 400
    cam.location = at
    cam.rotation_euler = (to - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    return cam


def engine(quick: bool) -> None:
    if quick:
        try:
            scene.render.engine = "BLENDER_EEVEE"
        except TypeError:
            scene.render.engine = "BLENDER_EEVEE_NEXT"
        scene.eevee.taa_render_samples = 32
        for flag in ("use_raytracing", "use_shadows"):
            if hasattr(scene.eevee, flag):
                setattr(scene.eevee, flag, True)
    else:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = int(
            next((a.split("=")[1] for a in what if a.startswith("samples=")), "96")
        )
        scene.cycles.use_denoising = True


SCALE = float(next((a.split("=")[1] for a in what if a.startswith("scale=")), "1"))


def shoot(name: str, cam: bpy.types.Object, size: tuple[int, int], open_lid: bool = False) -> None:
    size = (int(size[0] * SCALE), int(size[1] * SCALE))
    for obj in lid:
        obj.hide_render = open_lid
    lamp.hide_render = not open_lid
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.filepath = str(out / name)
    bpy.ops.render.render(write_still=True)


# a soft light from above for the view without the roof: the walls shade the rooms from the sun
lamp = bpy.data.objects.new("lamp", bpy.data.lights.new("lamp", "AREA"))
lamp.data.shape = "RECTANGLE"
lamp.data.size, lamp.data.size_y = 5.0, 9.0
lamp.data.energy = 900
lamp.location = (centre.x, centre.y, 8.0)
scene.collection.objects.link(lamp)
lamp.hide_render = True
out.mkdir(parents=True, exist_ok=True)
engine(FAST)
if "west" in what:
    shoot(
        "vid_s_yugo_zapada.png",
        camera("sw", (17.2, 13.2, 2.1), centre + Vector((-0.6, -0.5, -0.3)), 30),
        (1920, 1080),
    )
if "front" in what:  # straight at the facade, from across the pool, at eye height
    shoot(
        "vid_pryamo_ot_basseina.png",
        camera("w", (15.8, 22.3, 2.2), Vector((centre.x, 22.3, 2.0)), 24),
        (1920, 1080),
    )
if "north" in what:
    shoot(
        "vid_s_severo_zapada.png",
        camera("nw", (17.5, 29.5, 4.6), centre + Vector((-0.5, 0.5, -0.6)), 32),
        (1920, 1080),
    )
if "inside" in what:
    shoot("vid_bez_kryshi.png", camera("top", (25.6, 20.8, 15.5), centre + Vector((0.0, 0.0, -1.4)), 30), (1920, 1080), open_lid=True)  # fmt: skip
if "orbit" in what:
    engine(True)
    scene.eevee.taa_render_samples = 16
    # the quick engine draws refracting glass as grain at this few samples: plain see-through glass
    for mat in bpy.data.materials:
        shader = (
            next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if mat.node_tree
            else None
        )
        if shader and shader.inputs["Transmission Weight"].default_value > 0:
            shader.inputs["Transmission Weight"].default_value = 0.0
            shader.inputs["Alpha"].default_value = 0.28
            if hasattr(mat, "surface_render_method"):
                mat.surface_render_method = "BLENDED"
    cam = camera("orbit", (0, 0, 0), centre, 28)
    frames = int(next((a.split("=")[1] for a in what if a.startswith("frames=")), "144"))
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    for obj in lid:
        obj.hide_render = False
    for i in range(frames):
        t = i / (frames - 1)
        ease = t * t * (3 - 2 * t)
        angle = math.radians(225 - 75 * ease)
        radius, height = 12.5 - 1.5 * math.sin(math.pi * ease), 2.2 + 2.6 * ease
        at = Vector(
            (centre.x + radius * math.cos(angle), centre.y + radius * math.sin(angle), height)
        )
        cam.location = at
        cam.rotation_euler = (
            (centre + Vector((0, 0, -0.4)) - at).to_track_quat("-Z", "Y").to_euler()
        )
        scene.render.filepath = str(out / "orbit" / f"{i:04d}.png")
        bpy.ops.render.render(write_still=True)
