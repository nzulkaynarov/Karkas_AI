"""Views of a zone's draft (the pool complex, the summer kitchen) among what stands on the plot.

blender -b --factory-startup -P pool_render.py -- <pool.json> <preview.glb> <out_dir> <what>

The setting is the plot's own viewing model (`01_BASE_GEOMETRY/preview.glb`): the old house, the
veranda, the sauna, the fences and the owner's other zones. The plain volume of the pool's zone
is taken out of it and the draft is put in its place. what: veranda, terrace, above, plan for
the pool; table, hearth, over for the summer kitchen; lawn, ramp, passage, podium, east, step,
walk, decks for the stair podium — comma separated; `fast` for the quick engine; ev=, sun=, sky= to tune the light.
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
setting, out, what = Path(args[1]), Path(args[2]), set(args[3].split(","))
M = 0.001


def opt(name: str, default: str) -> float:
    return float(next((a.split("=")[1] for a in what if a.startswith(f"{name}=")), default))


# colour, roughness, metallic, alpha
MATS = {
    "concrete": ((0.42, 0.41, 0.39), 0.85, 0.0, 1.0),
    "fill": ((0.4, 0.36, 0.3), 0.95, 0.0, 1.0),
    "screed": ((0.5, 0.5, 0.48), 0.9, 0.0, 1.0),
    "gravel": ((0.38, 0.38, 0.36), 0.95, 0.0, 1.0),
    "drymix": ((0.5, 0.49, 0.46), 0.95, 0.0, 1.0),
    "travertine": ((0.56, 0.47, 0.34), 0.6, 0.0, 1.0),
    "mosaic": ((0.05, 0.30, 0.42), 0.25, 0.0, 1.0),
    "steel": ((0.6, 0.61, 0.62), 0.25, 1.0, 1.0),
    "plastic": ((0.85, 0.85, 0.83), 0.4, 0.0, 1.0),
    "wood": ((0.36, 0.23, 0.13), 0.6, 0.0, 1.0),
    "pvc": ((0.7, 0.72, 0.72), 0.5, 0.0, 1.0),
    "cloth": ((0.72, 0.69, 0.62), 0.9, 0.0, 1.0),
    "water": ((0.10, 0.45, 0.55), 0.04, 0.0, 0.45),
    "brick": ((0.45, 0.2, 0.13), 0.85, 0.0, 1.0),
    "plaster": ((0.6, 0.53, 0.42), 0.8, 0.0, 1.0),
    "stove": ((0.03, 0.03, 0.03), 0.5, 0.6, 1.0),
    "dark_metal": ((0.035, 0.037, 0.04), 0.45, 0.7, 1.0),
    "roof": ((0.03, 0.032, 0.035), 0.5, 0.5, 1.0),
    "wood_light": ((0.5, 0.33, 0.17), 0.6, 0.0, 1.0),
    "stone_dark": ((0.1, 0.1, 0.1), 0.35, 0.0, 1.0),
    "membrane": ((0.12, 0.12, 0.12), 0.9, 0.0, 1.0),
    "white": ((0.75, 0.76, 0.77), 0.3, 0.8, 1.0),
    "decking": ((0.46, 0.33, 0.19), 0.6, 0.0, 1.0),
    "alu": ((0.5, 0.52, 0.54), 0.35, 0.9, 1.0),
}


def material(key: str) -> bpy.types.Material:
    name = f"pool_{key}"
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    colour, rough, metal, alpha = MATS[key]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (*colour, 1.0)
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metal
    if alpha < 1:
        shader.inputs["Alpha"].default_value = alpha
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
    if key in ("travertine", "mosaic"):  # slabs 600 × 600 or tesserae 25 × 25, a thin joint
        step, joint = (0.6, 0.01) if key == "travertine" else (0.05, 0.08)
        geometry = nodes.new("ShaderNodeNewGeometry")
        split = nodes.new("ShaderNodeSeparateXYZ")
        links.new(geometry.outputs["Position"], split.inputs[0])
        edges = []
        for axis in ("X", "Y"):
            scale = nodes.new("ShaderNodeMath")
            scale.operation = "MULTIPLY"
            scale.inputs[1].default_value = 1.0 / step
            links.new(split.outputs[axis], scale.inputs[0])
            saw = nodes.new("ShaderNodeMath")
            saw.operation = "FRACT"
            links.new(scale.outputs[0], saw.inputs[0])
            edge = nodes.new("ShaderNodeMath")
            edge.operation = "GREATER_THAN"
            edge.inputs[1].default_value = joint
            links.new(saw.outputs[0], edge.inputs[0])
            edges.append(edge)
        both = nodes.new("ShaderNodeMath")
        both.operation = "MULTIPLY"
        links.new(edges[0].outputs[0], both.inputs[0])
        links.new(edges[1].outputs[0], both.inputs[1])
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 2.0 if key == "travertine" else 40.0
        tone = nodes.new("ShaderNodeMix")
        tone.data_type = "RGBA"
        tone.inputs[6].default_value = (*(c * 0.82 for c in colour), 1.0)
        tone.inputs[7].default_value = (*(min(c * 1.15, 1.0) for c in colour), 1.0)
        links.new(noise.outputs[0], tone.inputs[0])
        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs[6].default_value = (*(c * 0.55 for c in colour), 1.0)
        links.new(both.outputs[0], mix.inputs[0])
        links.new(tone.outputs[2], mix.inputs[7])
        links.new(mix.outputs[2], shader.inputs["Base Color"])
    return mat


def solid(
    name: str, poly: list[list[float]], y0: float, y1: float, mat: str, axis: str = "y"
) -> bpy.types.Object:
    n = len(poly)
    if axis == "z":  # an upright body: the polygon is in plan
        verts = [(x * M, y * M, y0 * M) for x, y in poly] + [
            (x * M, y * M, y1 * M) for x, y in poly
        ]
    elif axis == "x":  # pushed along x: the polygon is in y–z
        verts = [(y0 * M, y * M, z * M) for y, z in poly] + [
            (y1 * M, y * M, z * M) for y, z in poly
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


for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
scene = bpy.context.scene
bpy.ops.import_scene.gltf(filepath=str(setting))
x0, y0 = zone["origin"]
w, length = zone["size"]
box = (x0 * M, y0 * M, (x0 + w) * M, (y0 + length) * M)
gone = 0
for o in [o for o in bpy.data.objects if o.type == "MESH"]:
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    lo = [min(p[i] for p in pts) for i in range(3)]
    hi = [max(p[i] for p in pts) for i in range(3)]
    same = all(abs(a - b) < 0.02 for a, b in zip((lo[0], lo[1], hi[0], hi[1]), box, strict=True))
    if same and hi[2] < zone["floor"] * M + 0.02:  # the plain volume the owner marked the zone by
        bpy.data.objects.remove(o)
        gone += 1
    elif hi[2] - lo[2] > 3.0 and abs(lo[0] - 6.25) < 0.02 and abs(hi[0] - 15.274) < 0.02:
        # the volume of the house that is not built yet: shown as a pale ghost, never as a wall
        ghost = bpy.data.materials.new("ghost")
        ghost.use_nodes = True
        shader = next(n for n in ghost.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        shader.inputs["Base Color"].default_value = (0.8, 0.8, 0.78, 1.0)
        shader.inputs["Alpha"].default_value = 0.12
        if hasattr(ghost, "surface_render_method"):
            ghost.surface_render_method = "BLENDED"
        o.data.materials.clear()
        o.data.materials.append(ghost)
        o.visible_shadow = False
print("zone volumes taken out:", gone)
# things of the neighbours the draft changes: swap.json beside the draft gives each its new body
swap = Path(args[0]).with_name("swap.json")
for new in json.loads(swap.read_text(encoding="utf-8")) if swap.is_file() else []:
    for o in [o for o in bpy.data.objects if o.type == "MESH"]:
        pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
        ends = [f(p[i] for p in pts) / M for f in (min, max) for i in range(3)]
        if all(abs(a - b) < 20 for a, b in zip(ends, new["was"], strict=True)):
            mesh = bpy.data.meshes.new(new["name"])
            mesh.from_pydata([[c * M for c in v] for v in new["verts"]], [], new["faces"])
            for m in o.data.materials:
                mesh.materials.append(m)
            changed = bpy.data.objects.new(new["name"], mesh)
            scene.collection.objects.link(changed)
            bpy.data.objects.remove(o)
            print("swapped:", new["name"])
            break
for p in zone["parts"]:
    solid(p["element"], p["poly"], p["y0"], p["y1"], p["mat"], p.get("axis", "y"))

# light: a warm sun from the south-west and a neutral sky, so nothing turns blue
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy = opt("sun", "2.2")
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
back.inputs["Strength"].default_value = opt("sky", "0.3")
# what the camera sees behind the plot is a plain pale sky, whatever lights the scene
seen = world.node_tree.nodes.new("ShaderNodeBackground")
seen.inputs["Color"].default_value = (0.62, 0.74, 0.86, 1.0)
seen.inputs["Strength"].default_value = 1.0
ray = world.node_tree.nodes.new("ShaderNodeLightPath")
pick = world.node_tree.nodes.new("ShaderNodeMixShader")
world.node_tree.links.new(ray.outputs["Is Camera Ray"], pick.inputs[0])
world.node_tree.links.new(back.outputs[0], pick.inputs[1])
world.node_tree.links.new(seen.outputs[0], pick.inputs[2])
world.node_tree.links.new(
    pick.outputs[0], next(n for n in world.node_tree.nodes if n.type == "OUTPUT_WORLD").inputs[0]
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
scene.view_settings.exposure = opt("ev", "-0.4")
if hasattr(scene.view_settings, "use_white_balance"):  # the sky's blue is taken out of the picture
    scene.view_settings.use_white_balance = True
    scene.view_settings.white_balance_temperature = opt("wb", "8600")

if "fast" in what:
    try:
        scene.render.engine = "BLENDER_EEVEE"
    except TypeError:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.eevee.taa_render_samples = 48
    for flag in ("use_raytracing", "use_shadows"):
        if hasattr(scene.eevee, flag):
            setattr(scene.eevee, flag, True)
else:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = int(opt("samples", "96"))
    scene.cycles.use_denoising = True

centre = Vector(((x0 + w / 2) * M, (y0 + length / 2) * M, zone["floor"] * M))
basin = zone.get("basin", {}).get("clear") or [x0, y0, x0 + w, y0 + length]
water = Vector(((basin[0] + basin[2]) / 2 * M, (basin[1] + basin[3]) / 2 * M, zone["floor"] * M))


def shoot(
    name: str, at: tuple[float, float, float], to: Vector, lens: float, ortho: float = 0.0
) -> None:
    cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    cam.data.clip_end = 400
    if ortho:
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = ortho
    else:
        cam.data.lens = lens
    cam.location = at
    cam.rotation_euler = (to - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    scene.render.resolution_percentage = int(opt("scale", "100"))
    scene.render.filepath = str(out / name)
    bpy.ops.render.render(write_still=True)


out.mkdir(parents=True, exist_ok=True)
if "veranda" in what:  # as a person leaving the veranda sees it, at eye height
    shoot("vid_s_verandy.png", (20.97, 14.3, 2.15), water + Vector((0.0, 1.2, 0.0)), 22)
if "terrace" in what:  # from the corner of the terrace by the kitchen, towards the sauna and house
    shoot("vid_s_terrasy.png", (16.5, 24.5, 2.15), water + Vector((1.5, -0.8, 0.0)), 21)
if "above" in what:  # from over the garden, the whole complex with its neighbours
    shoot("vid_sverhu.png", (13.0, 30.5, 9.5), centre + Vector((0.8, -0.2, 0.0)), 30)
if "plan" in what:  # straight down
    shoot(
        "vid_plan.png",
        (centre.x + 1.2, centre.y, 40.0),
        centre + Vector((1.2, 0.001, 0.0)),
        0,
        17.0,
    )
# the summer kitchen
if "table" in what:  # from the pool's terrace, as a person walking to the table sees it
    shoot("vid_s_terrasy_basseina.png", (20.4, 20.6, 2.15), centre + Vector((-0.5, 0.6, 0.9)), 22)
if "hearth" in what:  # from under the canopy, along the line to the hearth
    shoot("vid_ot_stola.png", (23.6, 25.5, 2.15), centre + Vector((-2.2, 1.0, 0.7)), 20)
if "over" in what:  # from over the pool, the whole kitchen with the sauna beside it
    shoot("vid_sverhu.png", (19.5, 17.5, 8.5), centre + Vector((0.4, 0.0, 0.4)), 26)
# the stair podium
if "lawn" in what:  # from the lawn, as a person coming from the new house sees the wide flight
    shoot("vid_s_gazona.png", (14.2, 17.0, 1.65), Vector((21.0, 14.9, 0.7)), 24)
if "ramp" in what:  # from the garden south of the ramp, up along it to the sauna
    shoot("vid_na_pandus.png", (28.5, 6.4, 1.65), Vector((26.9, 14.0, 0.6)), 24)
if "passage" in what:  # from the podium, straight to the sauna's platform and the ramp
    shoot("vid_s_podiuma_k_saune.png", (20.6, 15.0, 2.15), Vector((27.0, 15.9, 0.9)), 22)
if "podium" in what:  # from over the lawn, the podium between the veranda, the pool and the sauna
    shoot("vid_sverhu.png", (15.4, 21.5, 8.0), Vector((22.6, 14.4, 0.4)), 26)
if "east" in what:  # from over the garden's south-east, the ramp among its neighbours
    shoot("vid_sverhu_s_yuga.png", (29.4, 5.5, 7.0), Vector((25.6, 14.6, 0.3)), 26)
if "step" in what:  # from the lawn, the one step between the new house and the veranda
    shoot("vid_na_stupen.png", (13.2, 11.2, 1.65), Vector((17.6, 15.6, 0.5)), 22)
if "walk" in what:  # from the porch of the new house, along the podium to the sauna
    shoot("vid_s_kryltsa.png", (15.3, 16.0, 2.15), Vector((27.0, 15.2, 0.8)), 20)
if "decks" in what:  # from over the kitchen, the one deck of the pool, the podium and the sauna
    shoot("vid_nastil.png", (17.0, 29.0, 11.0), Vector((22.0, 16.5, 0.3)), 26)
