"""The master 3D model as a file for a person's own programs («Модель для Blender»).

The stock editor exports the project (GLB, checked part by part), the portal keeps the last
file with the project version it was built from, so an older file says so. Nothing comes back
this way: a render is handed in as a room view.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from karkas_ai.services import pascal_scene

FILE = "model.glb"
RECORD = "model.json"


def export_dir(wip_dir: Path) -> Path:
    return wip_dir / "D01_Architecture_Layout" / "pascal" / "export"


def current(wip_dir: Path) -> dict[str, Any] | None:
    """The last file built: its version, time and size; None before the first one."""
    folder = export_dir(wip_dir)
    try:
        record = json.loads((folder / RECORD).read_text(encoding="utf-8"))
        return {**record, "size_bytes": (folder / FILE).stat().st_size}
    except (OSError, ValueError):
        return None


def build(
    wip_dir: Path,
    *,
    read_version: Callable[[], int],
    export: Callable[[], bytes],
) -> dict[str, Any]:
    """Export the project and keep the file. The version is read before the export: a change
    made meanwhile leaves the file marked older, never newer than it is."""
    version = read_version()
    data = export()
    if not data.startswith(b"glTF"):
        raise pascal_scene.PascalSceneError("Редактор выгрузил не модель GLB.")
    folder = export_dir(wip_dir)
    folder.mkdir(parents=True, exist_ok=True)
    record = {"version": version, "built_at": datetime.now(UTC).isoformat(timespec="seconds")}
    for name, content in (
        (FILE, data),
        (RECORD, json.dumps(record).encode("utf-8")),
    ):
        tmp = folder / f".{name}.partial"
        tmp.write_bytes(content)
        tmp.replace(folder / name)
    return record


#: One export at a time: two photos asked together wait for the same file.
_lock = threading.Lock()


def fresh(
    wip_dir: Path,
    *,
    read_version: Callable[[], int],
    export: Callable[[], bytes],
) -> bytes:
    """The model as it is now: the kept file while the project has not changed since, else a
    new export. A room's photo then takes the render's time, not a new export's minutes."""
    with _lock:
        last = current(wip_dir)
        if last is None or last["version"] != read_version():
            build(wip_dir, read_version=read_version, export=export)
        return (export_dir(wip_dir) / FILE).read_bytes()


def failure_text(error: str | None) -> str:
    """Why the file was not built, for the card: the detail stays in the job list."""
    return "сервер занят" if "занят" in (error or "") else "редактор не выгрузил модель"
