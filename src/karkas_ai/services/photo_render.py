"""Realistic photos of the furnish scene, rendered by headless Blender on this server.

The furnish page sends the scene as the Pascal editor exports it (GLB) and the camera of the
shot; `scripts/render_furnish_photo.py` renders it: `fast` with EEVEE on the GPU, `high` with
Cycles on the CPU. A photo is a D05 draft in `02_WORK_IN_PROGRESS/D05_Visuals_Landscape/
furnish_photos/<id>/` (scene.glb, camera.json, photo.png, photo.json); it never touches
`01_BASE_GEOMETRY`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from karkas_ai.models import SectionCut

PHOTO_DIR = Path("D05_Visuals_Landscape") / "furnish_photos"
QUALITIES = ("fast", "high")
Quality = Literal["fast", "high"]
_ID_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")
_GLB_MAGIC = b"glTF"
_RESULT_PREFIX = "PHOTO_RESULT "
_NODE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,120}$")
MAX_HIDDEN_IDS = 20000


class PhotoError(ValueError):
    pass


class PhotoNotFoundError(LookupError):
    pass


def photos_dir(wip_dir: Path) -> Path:
    return wip_dir / PHOTO_DIR


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _photo_dir(wip_dir: Path, photo_id: str) -> Path:
    if not _ID_RE.match(photo_id):
        raise PhotoError("Неверный номер фото.")
    return photos_dir(wip_dir) / photo_id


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


def _validate_camera(camera: dict[str, Any]) -> dict[str, Any]:
    position = camera.get("position")
    if not (
        isinstance(position, list)
        and len(position) == 3
        and all(isinstance(v, int | float) for v in position)
    ):
        raise PhotoError("Камера: нужна позиция [x, y, z].")
    quaternion = camera.get("quaternion")
    if quaternion is not None and not (
        isinstance(quaternion, list)
        and len(quaternion) == 4
        and all(isinstance(v, int | float) for v in quaternion)
    ):
        raise PhotoError("Камера: поворот — кватернион [x, y, z, w].")
    resolution = camera.get("resolution") or {"w": 1920, "h": 1080}
    w, h = resolution.get("w"), resolution.get("h")
    if not (isinstance(w, int) and isinstance(h, int) and 16 <= w <= 4096 and 16 <= h <= 4096):
        raise PhotoError("Камера: размер кадра от 16 до 4096 точек.")
    fov = camera.get("fov")
    if fov is not None and not (isinstance(fov, int | float) and 5 <= fov <= 150):
        raise PhotoError("Камера: угол обзора от 5° до 150°.")
    hidden = camera.get("hidden_ids") or []
    if not (
        isinstance(hidden, list)
        and len(hidden) <= MAX_HIDDEN_IDS
        and all(isinstance(v, str) and _NODE_ID_RE.match(v) for v in hidden)
    ):
        raise PhotoError("Скрытые слои: нужен список узлов редактора.")
    section = camera.get("section")
    if section is not None:
        try:
            section = SectionCut.model_validate(section).model_dump()
        except ValueError as exc:
            raise PhotoError("Сечение: неверные параметры.") from exc
    return {
        "position": position,
        "quaternion": quaternion or [0, 0, 0, 1],
        "fov": fov or 50,
        "resolution": {"w": w, "h": h},
        # what the page hides (editor node ids, GLB extras.pascalId) and its section cut
        "hidden_ids": hidden,
        "section": section if section and section["enabled"] else None,
    }


def create_photo(
    wip_dir: Path,
    *,
    scene_glb: bytes,
    camera: dict[str, Any],
    quality: str,
    variant: str,
    requested_by: str,
    max_scene_bytes: int,
    view_id: str | None = None,
) -> dict[str, Any]:
    """Store the request (scene, camera) and return its record, status `queued`."""
    if quality not in QUALITIES:
        raise PhotoError("Качество: fast или high.")
    if len(scene_glb) > max_scene_bytes:
        raise PhotoError(f"Сцена больше {max_scene_bytes // (1024 * 1024)} МБ.")
    if not scene_glb.startswith(_GLB_MAGIC):
        raise PhotoError("Сцена должна быть моделью GLB.")
    cam = _validate_camera(camera)
    photo_id = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
    folder = _photo_dir(wip_dir, photo_id)
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "scene.glb").write_bytes(scene_glb)
    _write_json(folder / "camera.json", cam)
    record = {
        "id": photo_id,
        "variant": variant,
        "view_id": view_id,
        "quality": quality,
        "requested_by": requested_by,
        "requested_at": _now(),
        "status": "queued",
        "resolution": cam["resolution"],
        "render_seconds": None,
        "error": None,
    }
    _write_json(folder / "photo.json", record)
    return record


def get_photo(wip_dir: Path, photo_id: str) -> dict[str, Any]:
    path = _photo_dir(wip_dir, photo_id) / "photo.json"
    if not path.is_file():
        raise PhotoNotFoundError(f"Фото {photo_id} не найдено.")
    return dict(json.loads(path.read_text(encoding="utf-8")))


def photo_image(wip_dir: Path, photo_id: str) -> Path:
    path = _photo_dir(wip_dir, photo_id) / "photo.png"
    if not path.is_file():
        raise PhotoNotFoundError(f"Фото {photo_id} ещё не готово.")
    return path


def list_photos(wip_dir: Path, limit: int = 30) -> list[dict[str, Any]]:
    root = photos_dir(wip_dir)
    if not root.is_dir():
        return []
    ids = sorted((p.name for p in root.iterdir() if _ID_RE.match(p.name)), reverse=True)
    photos = []
    for photo_id in ids[:limit]:
        try:
            photos.append(get_photo(wip_dir, photo_id))
        except (PhotoNotFoundError, json.JSONDecodeError):
            continue
    return photos


def _update(wip_dir: Path, photo_id: str, **fields: Any) -> dict[str, Any]:
    record = get_photo(wip_dir, photo_id) | fields
    _write_json(_photo_dir(wip_dir, photo_id) / "photo.json", record)
    return record


def render_photo(
    wip_dir: Path,
    photo_id: str,
    *,
    blender_cmd: Path,
    script: Path,
    timeout_s: int,
    progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Run Blender for a stored request; the record ends `done` or `failed`."""
    folder = _photo_dir(wip_dir, photo_id)
    record = _update(wip_dir, photo_id, status="rendering", started_at=_now())
    if progress:
        engine = "EEVEE, видеокарта" if record["quality"] == "fast" else "Cycles, процессор"
        progress(20, f"Рендер фото ({engine})")
    cmd = [
        str(blender_cmd),
        "-b",
        "--factory-startup",
        "--python",
        str(script),
        "--",
        str(folder / "scene.glb"),
        str(folder / "camera.json"),
        str(folder / "photo.png"),
        "--quality",
        record["quality"],
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
    except subprocess.TimeoutExpired:
        _update(wip_dir, photo_id, status="failed", error=f"Рендер дольше {timeout_s} с.")
        raise PhotoError(f"Рендер дольше {timeout_s} с.") from None
    result = next(
        (
            json.loads(line[len(_RESULT_PREFIX) :])
            for line in proc.stdout.splitlines()
            if line.startswith(_RESULT_PREFIX)
        ),
        None,
    )
    if proc.returncode != 0 or result is None or not (folder / "photo.png").is_file():
        tail = "\n".join((proc.stderr or proc.stdout).strip().splitlines()[-5:])
        _update(wip_dir, photo_id, status="failed", error=tail or "Рендер не выдал фото.")
        raise PhotoError(tail or "Рендер не выдал фото.")
    return _update(
        wip_dir,
        photo_id,
        status="done",
        finished_at=_now(),
        render_seconds=result.get("render_seconds"),
        engine=result.get("engine"),
    )
