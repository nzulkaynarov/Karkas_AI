"""The plot context: a GLB's triangles as a Pascal imported mesh, in Pascal's frame."""

from __future__ import annotations

import json
import math
import struct

from karkas_ai.services.pascal_models import glb_primitives


def _glb(positions: list[float], indices: list[int], rotation: list[float]) -> bytes:
    pos = struct.pack(f"<{len(positions)}f", *positions)
    idx = struct.pack(f"<{len(indices)}H", *indices)
    idx += b"\0" * (-len(idx) % 4)
    gltf = {
        "asset": {"version": "2.0"},
        "nodes": [{"mesh": 0, "rotation": rotation}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [1.0, 0.0, 0.0, 0.5]}}],
        "buffers": [{"byteLength": len(pos) + len(idx)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
            {"buffer": 0, "byteOffset": len(pos), "byteLength": len(idx)},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(positions) // 3, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": len(indices), "type": "SCALAR"},
        ],
    }
    text = json.dumps(gltf).encode()
    text += b" " * (-len(text) % 4)
    body = pos + idx
    chunks = (
        struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(body), b"BIN\0")
    )
    total = 12 + len(chunks) + len(body)
    return struct.pack("<4sII", b"glTF", 2, total) + chunks + body


def test_z_up_model_lands_in_pascal_frame() -> None:
    # Blender's export: Z-up data under a -90° turn about X, i.e. (x, y, z) -> (x, z, -y)
    s = math.sqrt(0.5)
    data = _glb([1.0, 2.0, 3.0, 0.0, 0.0, 0.0, 4.0, 5.0, 6.0], [0, 1, 2], [-s, 0.0, 0.0, s])
    [prim] = glb_primitives(data)
    assert prim["positions"] == [1.0, 3.0, -2.0, 0.0, 0.0, 0.0, 4.0, 6.0, -5.0]
    assert prim["indices"] == [0, 1, 2]
    assert prim["color"] == "#ff0000"
    assert prim["opacity"] == 0.5
