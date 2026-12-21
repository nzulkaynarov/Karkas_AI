"""Own 3D models in the master Pascal project: uploaded by the ГИП, prepared on the server.

Pascal's viewer fetches catalog items from Pascal's own asset host, so a model uploaded into
the stock editor would show only there. Here a model goes in the way the plot does: as an
`imported-mesh` node (triangles inline), which the editor, the viewer, the photo export and
the IFC export (as IfcFurnishingElement) all draw.

1. `create_model`: the upload is stored as a D01 draft with its record (status `queued`).
2. `prepare_model` (a queued job): headless Blender (`scripts/prepare_pascal_model.py`) reads
   the file in the chosen units, joins it, simplifies it to the triangle limit, colours each
   material by its texture's mean, stands it on its base at the origin and writes a GLB.
3. `place_model`: the GLB's triangles become one node in the chosen room (its centre, on its
   floor) or beside the house; the ГИП moves or turns it in the editor afterwards.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import subprocess
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from karkas_ai.services.pascal_mcp import PascalMcp

MODELS_DIR = Path("D01_Architecture_Layout") / "pascal" / "models"
#: Formats Blender reads from one file (glTF binary, Wavefront, FBX, STL, Stanford).
FORMATS = (".glb", ".obj", ".fbx", ".stl", ".ply")
UNITS = {"m": 1.0, "cm": 0.01, "mm": 0.001}
#: Placement beside the house, not in a room.
OUTSIDE = "outside"
#: Marks the nodes this module made (metadata.kind), so they are found again.
NODE_KIND = "karkas-own-model"
_ID_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")
_RESULT_PREFIX = "MODEL_RESULT "


class ModelError(ValueError):
    """The upload or its preparation was refused."""


class ModelNotFoundError(LookupError):
    pass


def models_dir(wip_dir: Path) -> Path:
    return wip_dir / MODELS_DIR


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _model_dir(wip_dir: Path, model_id: str) -> Path:
    if not _ID_RE.match(model_id):
        raise ModelError("Неверный номер модели.")
    return models_dir(wip_dir) / model_id


def _write_json(path: Path, data: dict[str, Any]) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _update(wip_dir: Path, model_id: str, **fields: Any) -> dict[str, Any]:
    record = get_model(wip_dir, model_id) | fields
    _write_json(_model_dir(wip_dir, model_id) / "model.json", record)
    return record


def create_model(
    wip_dir: Path,
    *,
    data: bytes,
    filename: str,
    name: str,
    units: str,
    place: str,
    uploaded_by: str,
    max_bytes: int,
) -> dict[str, Any]:
    """Store the upload and its record; the record starts `queued`."""
    ext = Path(filename).suffix.lower()
    if ext not in FORMATS:
        raise ModelError("Формат: " + ", ".join(f.lstrip(".").upper() for f in FORMATS) + ".")
    if units not in UNITS:
        raise ModelError("Единицы: м, см или мм.")
    if not data:
        raise ModelError("Файл пустой.")
    if len(data) > max_bytes:
        raise ModelError(f"Файл больше {max_bytes // (1024 * 1024)} МБ.")
    if ext == ".glb" and not data.startswith(b"glTF"):
        raise ModelError("Файл не похож на модель GLB.")
    name = " ".join(name.split())[:120] or Path(filename).stem[:120]
    model_id = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
    folder = _model_dir(wip_dir, model_id)
    folder.mkdir(parents=True, exist_ok=False)
    (folder / f"source{ext}").write_bytes(data)
    record = {
        "id": model_id,
        "name": name,
        "filename": Path(filename).name[:200],
        "units": units,
        "place": place,
        "uploaded_by": uploaded_by,
        "uploaded_at": _now(),
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "status": "queued",
        "triangles_in": None,
        "triangles": None,
        "size_m": None,
        "node_id": None,
        "error": None,
    }
    _write_json(folder / "model.json", record)
    return record


def get_model(wip_dir: Path, model_id: str) -> dict[str, Any]:
    path = _model_dir(wip_dir, model_id) / "model.json"
    if not path.is_file():
        raise ModelNotFoundError("Модель не найдена.")
    return dict(json.loads(path.read_text(encoding="utf-8")))


def model_glb(wip_dir: Path, model_id: str) -> Path:
    path = _model_dir(wip_dir, model_id) / "model.glb"
    if not path.is_file():
        raise ModelNotFoundError("Модель ещё не готова.")
    return path


def list_models(wip_dir: Path) -> list[dict[str, Any]]:
    root = models_dir(wip_dir)
    if not root.is_dir():
        return []
    records = [
        json.loads((d / "model.json").read_text(encoding="utf-8"))
        for d in root.iterdir()
        if _ID_RE.match(d.name) and (d / "model.json").is_file()
    ]
    return sorted(records, key=lambda r: r["uploaded_at"], reverse=True)


def prepare_model(
    wip_dir: Path,
    model_id: str,
    *,
    blender_cmd: Path,
    script: Path,
    max_triangles: int,
    timeout_s: int,
) -> dict[str, Any]:
    """Blender turns the upload into a light GLB at the origin; returns the updated record."""
    record = _update(wip_dir, model_id, status="preparing")
    folder = _model_dir(wip_dir, model_id)
    source = next(folder.glob("source.*"))
    cmd = [
        str(blender_cmd),
        "-b",
        "--factory-startup",
        "--python",
        str(script),
        "--",
        str(source),
        str(folder / "model.glb"),
        record["units"],
        str(max_triangles),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
    except subprocess.TimeoutExpired:
        _update(
            wip_dir, model_id, status="failed", error=f"Подготовка модели дольше {timeout_s} с."
        )
        raise ModelError(f"Подготовка модели дольше {timeout_s} с.") from None
    result = next(
        (
            json.loads(line[len(_RESULT_PREFIX) :])
            for line in proc.stdout.splitlines()
            if line.startswith(_RESULT_PREFIX)
        ),
        None,
    )
    if proc.returncode != 0 or result is None or not (folder / "model.glb").is_file():
        detail = (result or {}).get("error") or (proc.stderr or proc.stdout).strip()[-300:]
        _update(wip_dir, model_id, status="failed", error=f"Сервер не подготовил модель: {detail}")
        raise ModelError(f"Сервер не подготовил модель: {detail}")
    return _update(
        wip_dir,
        model_id,
        status="prepared",
        triangles_in=result["triangles_in"],
        triangles=result["triangles"],
        size_m=result["size_m"],
    )


def placement(graph: dict[str, Any], place: str) -> tuple[str, list[float], str]:
    """Where a model goes: (level id, position in Pascal's frame, readable place).

    In a room: the room's centre, on its floor. Outside: on the ground, 3 m south of the
    house's south wall, in line with its middle."""
    nodes: dict[str, Any] = graph["nodes"]
    floors = {
        n.get("parentId"): float(n.get("elevation") or 0)
        for n in nodes.values()
        if n.get("type") == "slab" and n.get("plateRole") == "base"
    }
    if place != OUTSIDE:
        zone = nodes.get(place)
        if not zone or zone.get("type") != "zone" or len(zone.get("polygon") or []) < 3:
            raise ModelError("Такого помещения в модели нет.")
        polygon = zone["polygon"]
        cx = sum(p[0] for p in polygon) / len(polygon)
        cz = sum(p[1] for p in polygon) / len(polygon)
        level = zone["parentId"]
        return level, [round(cx, 3), floors.get(level, 0.0), round(cz, 3)], zone.get("name", "")
    walls = [n for n in nodes.values() if n.get("type") == "wall"]
    if not walls:
        raise ModelError("В модели нет стен: не к чему привязать модель.")
    level = walls[0]["parentId"]
    ends = [w["start"] for w in walls] + [w["end"] for w in walls]
    cx = (min(p[0] for p in ends) + max(p[0] for p in ends)) / 2
    south = max(p[1] for p in ends)
    return level, [round(cx, 3), 0.0, round(south + 3.0, 3)], "участок, у южной стены дома"


def place_model(
    wip_dir: Path, model_id: str, *, project: str, graph: dict[str, Any], pascal: PascalMcp
) -> dict[str, Any]:
    """Put the prepared model into the Pascal project as one node; returns the record."""
    record = get_model(wip_dir, model_id)
    level, position, where = placement(graph, record["place"])
    primitives = glb_primitives(model_glb(wip_dir, model_id).read_bytes())
    pascal.call("load_scene", {"id": project})
    answer = pascal.call(
        "apply_patch",
        {
            "patches": [
                {
                    "op": "create",
                    "parentId": level,
                    "node": {
                        "type": "imported-mesh",
                        "name": record["name"],
                        "position": position,
                        "rotation": [0, 0, 0],
                        "primitives": primitives,
                        "metadata": {
                            "kind": NODE_KIND,
                            "karkasModel": model_id,
                            "ifcType": "IFCFURNISHINGELEMENT",
                            "source": record["filename"],
                            "sha256": record["source_sha256"],
                        },
                    },
                }
            ]
        },
    )
    node_id = (answer.get("createdIds") or [None])[0]
    if not node_id:
        raise ModelError("Модель не удалось добавить в проект.")
    return _update(
        wip_dir, model_id, status="placed", node_id=node_id, placed_in=where, placed_at=_now()
    )


def fail(wip_dir: Path, model_id: str, error: str) -> None:
    _update(wip_dir, model_id, status="failed", error=error[:500])


def remove_model(
    wip_dir: Path, model_id: str, *, project: str, graph: dict[str, Any], pascal: PascalMcp
) -> None:
    """Take the model out of the Pascal project (if still there) and delete its files."""
    folder = _model_dir(wip_dir, model_id)
    if not (folder / "model.json").is_file():
        raise ModelNotFoundError("Модель не найдена.")
    ids = [
        n["id"]
        for n in graph["nodes"].values()
        if (n.get("metadata") or {}).get("karkasModel") == model_id
    ]
    if ids:
        pascal.call("load_scene", {"id": project})
        pascal.call("apply_patch", {"patches": [{"op": "delete", "id": i} for i in ids]})
    for path in folder.iterdir():
        path.unlink()
    folder.rmdir()


def in_scene(graph: dict[str, Any]) -> set[str]:
    """Ids of own models that have a node in the scene now (the ГИП may delete one there)."""
    return {
        str(n["metadata"]["karkasModel"])
        for n in graph["nodes"].values()
        if (n.get("metadata") or {}).get("kind") == NODE_KIND
        and (n.get("metadata") or {}).get("karkasModel")
    }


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
