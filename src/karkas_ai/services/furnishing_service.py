"""Furnishing variants: Pascal scenes of the EH house with furniture, sanitary and lights.

A variant is a draft in `02_WORK_IN_PROGRESS/D01_Architecture_Layout/furnishing/`; it never
touches `01_BASE_GEOMETRY`. Each variant records the hash of `dream_home.ifc` it was laid
out on, so the portal can say when the house model changed after the variant was saved.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FURNISHING_DIR = Path("D01_Architecture_Layout") / "furnishing"
MAX_SCENE_BYTES = 20 * 1024 * 1024
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


class FurnishingError(ValueError):
    pass


class FurnishingNotFoundError(LookupError):
    pass


def furnishing_dir(wip_dir: Path) -> Path:
    return wip_dir / FURNISHING_DIR


def base_model_hash(base_geometry_dir: Path) -> str | None:
    path = base_geometry_dir / "dream_home.ifc"
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _path(wip_dir: Path, slug: str) -> Path:
    if not _SLUG_RE.match(slug):
        raise FurnishingError("Имя варианта: латиница в нижнем регистре, цифры и дефис.")
    return furnishing_dir(wip_dir) / f"{slug}.json"


def _summary(data: dict[str, Any], current_hash: str | None) -> dict[str, Any]:
    return {
        "slug": data["slug"],
        "name": data["name"],
        "saved_by": data["saved_by"],
        "saved_at": data["saved_at"],
        "base_ifc_sha256": data.get("base_ifc_sha256"),
        "model_changed": bool(current_hash and data.get("base_ifc_sha256") != current_hash),
    }


def list_variants(wip_dir: Path, base_geometry_dir: Path) -> list[dict[str, Any]]:
    current = base_model_hash(base_geometry_dir)
    out = []
    folder = furnishing_dir(wip_dir)
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            out.append(_summary(json.loads(path.read_text(encoding="utf-8")), current))
        except (OSError, ValueError, KeyError):
            continue
    return out


def get_variant(wip_dir: Path, base_geometry_dir: Path, slug: str) -> dict[str, Any]:
    path = _path(wip_dir, slug)
    if not path.is_file():
        raise FurnishingNotFoundError(f"Вариант расстановки не найден: {slug}")
    data = json.loads(path.read_text(encoding="utf-8"))
    return {**_summary(data, base_model_hash(base_geometry_dir)), "scene": data["scene"]}


def save_variant(
    wip_dir: Path,
    base_geometry_dir: Path,
    slug: str,
    *,
    name: str,
    scene: dict[str, Any],
    saved_by: str,
) -> dict[str, Any]:
    """Write the variant atomically; the scene must look like a Pascal scene graph."""
    path = _path(wip_dir, slug)
    if not isinstance(scene.get("nodes"), dict) or not isinstance(scene.get("rootNodeIds"), list):
        raise FurnishingError("Сцена не похожа на сцену Pascal: нет nodes / rootNodeIds.")
    data = {
        "slug": slug,
        "name": name.strip() or slug,
        "saved_by": saved_by,
        "saved_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "base_ifc_sha256": base_model_hash(base_geometry_dir),
        "scene": scene,
    }
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if len(payload.encode("utf-8")) > MAX_SCENE_BYTES:
        raise FurnishingError("Сцена больше 20 МБ: сохранение отклонено.")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{slug}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.chmod(tmp, 0o644)  # mkstemp creates 0600; a draft is readable like its neighbours
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return _summary(data, data["base_ifc_sha256"])
