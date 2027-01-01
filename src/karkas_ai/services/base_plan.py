"""The base's plan as the portal reads it: rooms, walls and openings of the house.

One JSON derived from the table of sizes by `scripts/base_plan_worker.py` (CAD runtime
Python). The full rebuild writes it; the sections' drawings, the views and the finishes of
the rooms read it. It records the SHA-256 of the base models it belongs to, like every
artifact derived from them (`services/site_freshness.py`).

Frame: millimetres, x east, y north, zero where the base has it.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from karkas_ai.services import object_plan, site_freshness

PLAN = Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/base_plan.json")
ENGINE = Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/scripts")
#: The worker belongs to the code, the table it reads to the object's folders.
WORKER = Path(__file__).resolve().parents[3] / "scripts" / "base_plan_worker.py"


class BasePlanError(RuntimeError):
    """The plan cannot be read or built; the text is for the person at the screen."""


def build(repo_root: Path, cad_python: Path, timeout_s: int = 120) -> dict[str, Any]:
    """Write the plan from the table of sizes as it stands now."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "plan.json"
        try:
            subprocess.run(  # noqa: S603 — our own worker, fixed arguments
                [str(cad_python), str(WORKER), str(out), str(repo_root / ENGINE)],
                check=True,
                cwd=repo_root,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            detail = getattr(exc, "stderr", "") or str(exc)
            raise BasePlanError(f"План основы не собрался: {detail.strip()[-300:]}") from exc
        plan: dict[str, Any] = json.loads(out.read_text(encoding="utf-8"))
    plan["sources"] = site_freshness.current_sources(repo_root / "01_BASE_GEOMETRY")
    path = repo_root / PLAN
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    return plan


def from_file(repo_root: Path, ifc: Path, cad_python: Path, name: str) -> dict[str, Any]:
    """Write the plan of a house whose base is its author's file, read from the file's bodies.

    The house of the pilot is built from a table of sizes; any other object brings the file
    its author drew. The rooms, walls and openings are found on the bodies themselves, as for
    an object of the plot, and the plan names its building: the sheets are titled by it.
    """
    from karkas_ai.services import object_takeoff

    try:
        data = object_takeoff.measure(repo_root, ifc, cad_python)
    except object_takeoff.TakeoffError as exc:
        raise BasePlanError(f"Файл основы не читается: {exc}") from exc
    plan = object_plan.of(data, name, repo_root, storeys=True)
    if plan is None:
        raise BasePlanError(
            "В файле основы не нашлось помещений: нужны стены, которые замыкают комнаты, и пол."
        )
    plan["name"] = name
    plan["from_file"] = ifc.name
    plan["sources"] = site_freshness.current_sources(repo_root / "01_BASE_GEOMETRY")
    path = repo_root / PLAN
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    return plan


def load(repo_root: Path) -> dict[str, Any]:
    path = repo_root / PLAN
    if not path.is_file():
        raise BasePlanError("План дома ещё не собран: нужна пересборка модели.")
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise BasePlanError("План дома не читается: нужна пересборка модели.") from exc
    if not isinstance(plan, dict) or not plan.get("rooms"):
        raise BasePlanError("В плане дома нет помещений: нужна пересборка модели.")
    return plan


def given_file(plan: dict[str, Any]) -> str:
    """The name the house's own file is given out under; none for a house built from a table."""
    if not plan.get("from_file"):
        return ""
    return str(plan.get("name") or "Дом").replace(" ", "_") + ".ifc"


def file_names(repo_root: Path) -> tuple[str, ...]:
    """The house's own file among the files for work, where the house came as a file."""
    try:
        name = given_file(load(repo_root))
    except BasePlanError:
        return ()
    return (name,) if name else ()


_KINDS = {"door": "IfcDoor", "window": "IfcWindow"}


def as_section(plan: dict[str, Any]) -> dict[str, Any]:
    """The plan in the shape «Модель» → «План» draws: wall outlines, openings, rooms.

    The pilot's screen plan is a slice of its model kept beside the electrics; a house that
    came as its author's file has none, and its plan is drawn from the plan of the house.
    """
    openings: list[dict[str, Any]] = []
    passages: list[dict[str, Any]] = []
    count = {"IfcDoor": 0, "IfcWindow": 0}
    for wall in plan.get("walls", []):
        for opening in wall.get("openings", []):
            kind = _KINDS.get(str(opening.get("kind")))
            item = {"name": str(opening.get("name") or ""), "bbox": list(opening["rect"])}
            if kind:
                count[kind] += 1  # a file gives no marks: doors and windows in the walls' order
                mark = f"{'Д' if kind == 'IfcDoor' else 'О'}{count[kind]}"
                openings.append({**item, "kind": kind, "mark": mark})
            else:
                passages.append({**item, "kind": "IfcOpeningElement", "wall": wall.get("name")})
    return {
        "bounds_mm": list(plan.get("outline") or [0, 0, 0, 0]),
        "wall_polys": [
            {"ext": part.get("outer", []), "holes": part.get("holes", [])}
            for part in plan.get("wall_section", [])
        ],
        "openings": openings,
        "passages": passages,
        "captions": [{"text": t, "x": x, "y": y} for t, x, y in object_plan.captions(plan)],
        "rooms": [
            {
                "num": int(room["number"]),
                "name": str(room["name"]),
                "bounds": list(room["rect"]),
                "center": list(room["label"]),
                "area_m2": room.get("area_m2"),
            }
            for room in rooms(plan)
        ],
    }


def rooms(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """The rooms by number, each with its clear outline, mm."""
    return sorted(plan.get("rooms", []), key=lambda r: int(r["number"]))


def room_height(plan: dict[str, Any], room: dict[str, Any]) -> float:
    """From the room's own clean floor to the ceiling, mm: one floor may lie lower."""
    own = float(room.get("ceiling") or 0)  # a room of an object may have a ceiling of its own
    return (own or float(plan.get("ceiling") or 2700)) - float(room.get("floor") or 0)


def room_openings(
    plan: dict[str, Any], room: dict[str, Any], tol: float = 5.0
) -> list[dict[str, Any]]:
    """The windows and doors in the walls around a room."""
    x0, y0, x1, y1 = room["rect"]
    out = []
    for wall in plan.get("walls", []):
        for o in wall["openings"]:
            ox0, oy0, ox1, oy1 = o["rect"]
            if wall["axis"] == "x":
                beside = abs(oy1 - y0) <= tol or abs(oy0 - y1) <= tol
                within = ox0 >= x0 - tol and ox1 <= x1 + tol
            else:
                beside = abs(ox1 - x0) <= tol or abs(ox0 - x1) <= tol
                within = oy0 >= y0 - tol and oy1 <= y1 + tol
            if beside and within:
                out.append(o)
    return out


def room_openings_m2(plan: dict[str, Any], room: dict[str, Any], tol: float = 5.0) -> float:
    """Area of the windows and doors in the walls around a room, m²."""
    x0, y0, x1, y1 = room["rect"]
    total = 0.0
    for wall in plan.get("walls", []):
        for o in wall["openings"]:
            ox0, oy0, ox1, oy1 = o["rect"]
            if wall["axis"] == "x":  # the wall runs along x: it bounds the room from below or above
                beside = abs(oy1 - y0) <= tol or abs(oy0 - y1) <= tol
                within = ox0 >= x0 - tol and ox1 <= x1 + tol
            else:
                beside = abs(ox1 - x0) <= tol or abs(ox0 - x1) <= tol
                within = oy0 >= y0 - tol and oy1 <= y1 + tol
            if beside and within:
                total += float(o["width"]) * float(o["height"]) / 1e6
    return total


_OPENING = {"window": "окно", "door": "дверь", "passage": "проём"}


def rooms_text(plan: dict[str, Any]) -> str:
    """The rooms in words: clear size, area, height and the openings in the walls around."""
    lines = []
    for room in rooms(plan):
        x0, y0, x1, y1 = room["rect"]
        area = f"{room['area_m2']:.2f}".replace(".", ",")
        lines.append(
            f"- {room['name']}: {round(x1 - x0)} × {round(y1 - y0)} мм (запад–восток × "
            f"север–юг), {area} м², потолок {round(room_height(plan, room))} мм"
        )
        for wall in plan.get("walls", []):
            for o in wall["openings"]:
                if room_openings_m2({"walls": [{**wall, "openings": [o]}]}, room) > 0:
                    lines.append(
                        f"  - {_OPENING.get(o['kind'], 'проём')} {round(o['width'])} × "
                        f"{round(o['height'])} мм, низ на {round(o['sill'])} мм от пола"
                    )
    return "\n".join(lines)
