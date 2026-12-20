"""Saved views of the furnish scene: a camera with the view settings, under a name.

A view is what a person framed and set up on the furnish page — the camera (as the editor's
`camera-controls:apply-pose` takes it), the hidden layers, the wall mode, the section cut and
the 2D/3D mode — plus the editor's own preview frame as a thumbnail. Views are shared by the
team (ГИП and прораб save; everyone opens). Stored in `02_WORK_IN_PROGRESS/D01_Architecture_Layout/
furnishing/views/<id>.json` + `<id>.png`; live data, outside Git like the photos.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from karkas_ai.models import FurnishView, FurnishViewSettings

VIEWS_DIR = Path("D01_Architecture_Layout") / "furnishing" / "views"
_ID_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_THUMBNAIL_BYTES = 8 * 1024 * 1024


class ViewError(ValueError):
    pass


class ViewNotFoundError(LookupError):
    pass


def views_dir(wip_dir: Path) -> Path:
    return wip_dir / VIEWS_DIR


def _paths(wip_dir: Path, view_id: str) -> tuple[Path, Path]:
    if not _ID_RE.match(view_id):
        raise ViewError("Неверный номер вида.")
    base = views_dir(wip_dir) / view_id
    return base.with_suffix(".json"), base.with_suffix(".png")


def _write_atomic(path: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _load(path: Path) -> FurnishView:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return FurnishView.model_validate(data)


def list_views(wip_dir: Path) -> list[FurnishView]:
    """All saved views, the newest first."""
    folder = views_dir(wip_dir)
    if not folder.is_dir():
        return []
    views = []
    for path in folder.glob("*.json"):
        try:
            views.append(_load(path))
        except ValueError:
            continue  # a broken file is skipped, not fatal for the list
    return sorted(views, key=lambda v: v.created_at, reverse=True)


def create_view(
    wip_dir: Path,
    *,
    name: str,
    settings: FurnishViewSettings,
    thumbnail: bytes | None,
    created_by: str,
    created_role: str,
) -> FurnishView:
    name = " ".join(name.split())
    if not name:
        raise ViewError("Дайте виду название.")
    if len(name) > 80:
        raise ViewError("Название вида — не длиннее 80 знаков.")
    if thumbnail is not None:
        if len(thumbnail) > MAX_THUMBNAIL_BYTES:
            raise ViewError("Миниатюра слишком большая.")
        if not thumbnail.startswith(_PNG_MAGIC):
            raise ViewError("Миниатюра должна быть PNG.")
    now = datetime.now(UTC)
    view_id = f"{now:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
    json_path, png_path = _paths(wip_dir, view_id)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    if thumbnail is not None:
        _write_atomic(png_path, thumbnail)
    view = FurnishView(
        id=view_id,
        name=name,
        settings=settings,
        has_thumbnail=thumbnail is not None,
        created_by=created_by,
        created_role=created_role,
        created_at=now.isoformat(timespec="seconds"),
    )
    _write_atomic(json_path, view.model_dump_json(indent=2).encode("utf-8"))
    return view


def view_thumbnail(wip_dir: Path, view_id: str) -> Path:
    _, png_path = _paths(wip_dir, view_id)
    if not png_path.is_file():
        raise ViewNotFoundError(view_id)
    return png_path


def delete_view(wip_dir: Path, view_id: str, *, by_name: str, by_role: str) -> None:
    """The author or the ГИП removes a view."""
    json_path, png_path = _paths(wip_dir, view_id)
    if not json_path.is_file():
        raise ViewNotFoundError(view_id)
    view = _load(json_path)
    if by_role != "gip" and view.created_by != by_name:
        raise PermissionError("Удалить вид может его автор или ГИП.")
    json_path.unlink()
    png_path.unlink(missing_ok=True)
