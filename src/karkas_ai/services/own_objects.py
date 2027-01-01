"""The objects led apart: the list of them, kept beside their roots.

Every object has a root, records and a portal of its own (`scripts/object_desk.py`). The list
is one file, `objects.json`, in the home of the objects: the key of each with its name, code,
the name of its house and the ports of its portal. A portal reads it to say where a building
of its plot is led as an object of its own; nothing else of another object is read.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FILE = "objects.json"


def registry(home: Path) -> dict[str, dict[str, Any]]:
    path = home / FILE
    try:
        return dict(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def keep(home: Path, found: dict[str, dict[str, Any]]) -> None:
    home.mkdir(parents=True, exist_ok=True)
    (home / FILE).write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")


def free_ports(found: dict[str, dict[str, Any]], http: int, https: int) -> tuple[int, int]:
    """The first pair of ports no object of the list holds: a removed object frees its pair."""
    taken = {(int(r["http"]), int(r["https"])) for r in found.values()}
    n = 0
    while any(http + n == a or https + n == b for a, b in taken):
        n += 1
    return http + n, https + n


def of_house(home: Path, house: str, but: Path | None = None) -> dict[str, Any] | None:
    """The object that leads the building of this name, never the one whose root is `but`."""
    for key, record in registry(home).items():
        if record.get("house") != house:
            continue
        if but is not None and (home / key / "root").resolve() == but.resolve():
            continue
        return {
            "key": key,
            "name": str(record["name"]),
            "code": str(record.get("code", "")),
            "http": int(record["http"]),
            "https": int(record["https"]),
        }
    return None
