"""Prepare an uploaded 3D model for the Pascal project (headless Blender).

    blender -b --factory-startup --python scripts/prepare_pascal_model.py -- \
        <source.glb|obj|fbx|stl|ply> <out.glb> <m|cm|mm> <max-triangles>

Reads the file, scales it from the chosen units to metres, joins it into one mesh (one
material slot per material), welds coincident vertices, simplifies it to the triangle limit
(Blender's Decimate), replaces each textured material's colour by its texture's mean colour
(Pascal's inline
meshes carry one colour per material, no textures), stands it on its base centred at the
origin and writes a GLB (Y up). Prints one line `MODEL_RESULT {json}` for
karkas_ai.services.pascal_models.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Matrix, Vector  # type: ignore[import-not-found]

UNITS = {"m": 1.0, "cm": 0.01, "mm": 0.001}
#: Vertices closer than this (m) are one: files split them along UV seams and hard edges,
#: and Decimate tears a model apart along such splits.
WELD_M = 0.0001


def _import(path: Path) -> None:
    ext = path.suffix.lower()
    if ext == ".glb":
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=str(path))
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=str(path))
    else:
        raise ValueError(f"unsupported format {ext}")


def _triangles(obj: bpy.types.Object) -> int:
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _flatten_textures(obj: bpy.types.Object) -> None:
    """Base colour from the texture's mean colour, as a plain factor the exporter writes."""
    for slot in obj.material_slots:
        material = slot.material
        if material is None or material.node_tree is None:
            continue
        bsdf = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        base = bsdf.inputs["Base Color"]
        if not base.is_linked:
            continue
        source = base.links[0].from_node
        image = getattr(source, "image", None)
        if image is None or image.size[0] == 0:
            continue
        pixels = list(image.pixels)  # RGBA floats, in the image's own colour space
        count = len(pixels) // 4
        step = max(1, count // 20000)
        picked = range(0, count, step)
        mean = [sum(pixels[4 * i + k] for i in picked) / len(picked) for k in range(3)]
        if image.colorspace_settings.name.lower().startswith("srgb"):
            mean = [_srgb_to_linear(c) for c in mean]
        for link in list(base.links):
            material.node_tree.links.remove(link)
        base.default_value = (*mean, 1.0)


def main() -> int:
    source, out, units, max_triangles = sys.argv[sys.argv.index("--") + 1 :]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _import(Path(source))
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        print("MODEL_RESULT " + json.dumps({"error": "в файле нет сеток"}))
        return 1
    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.make_single_user(object=True, obdata=True)
    bpy.ops.object.join()
    model = bpy.context.view_layer.objects.active
    for other in [o for o in bpy.context.scene.objects if o != model]:
        bpy.data.objects.remove(other, do_unlink=True)
    scale = UNITS[units]
    model.scale = [s * scale for s in model.scale]
    model.location = [c * scale for c in model.location]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    mesh = bmesh.new()
    mesh.from_mesh(model.data)
    bmesh.ops.remove_doubles(mesh, verts=mesh.verts, dist=WELD_M)
    mesh.to_mesh(model.data)
    mesh.free()

    triangles_in = _triangles(model)
    limit = int(max_triangles)
    if triangles_in > limit:
        decimate = model.modifiers.new("decimate", "DECIMATE")
        decimate.ratio = limit / triangles_in
        bpy.ops.object.modifier_apply(modifier=decimate.name)
    _flatten_textures(model)

    points = [v.co for v in model.data.vertices]
    low = Vector([min(p[i] for p in points) for i in range(3)])
    high = Vector([max(p[i] for p in points) for i in range(3)])
    centre = Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z))
    model.data.transform(Matrix.Translation(-centre))
    model.data.update()

    bpy.ops.export_scene.gltf(
        filepath=out, export_format="GLB", use_selection=True, export_yup=True
    )
    size = high - low
    result = {
        "triangles_in": triangles_in,
        "triangles": _triangles(model),
        # Pascal's frame: x, y up, z
        "size_m": [round(size.x, 3), round(size.z, 3), round(size.y, 3)],
        "materials": len(model.material_slots),
    }
    print("MODEL_RESULT " + json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
