"""A base file a person returned from their own editor: accepted, compared, worded.

The owner edits the house in SketchUp and returns an IFC. `scripts/base_return_worker.py`
(CAD runtime Python) reads the base model and the returned file the same way: elements by
name with their boxes, the holes of walls and footings, the parts of slabs. `compare`
turns the two readings into what a person asked for: checks of the file against the
package standard («Приём»), the changes «было → стало» element by element, and the rows
of the table of sizes each change would rewrite. Nothing here changes the table or the
base: a returned file is kept with its difference in `02_WORK_IN_PROGRESS/base_returns/`
(outside Git), and the change of the base stays a step of its own.

Frame: millimetres, x east, y north, zero where the base has it.
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from karkas_ai.services import base_plan

RETURNS = Path("02_WORK_IN_PROGRESS/base_returns")
BASE = Path("01_BASE_GEOMETRY/dream_home.ifc")
TABLE = base_plan.ENGINE / "freecad" / "eh_table.csv"
WORKER = Path(__file__).resolve().parents[3] / "scripts" / "base_return_worker.py"
MAX_BYTES = 64 * 1024 * 1024
TOL = 2  # mm: below this two readings of one size are the same size
GAP_MIN = 30  # mm: a free strip of a hole thinner than this is a mounting gap
#: Rebuilt from the table of sizes: an editor need not return them.
DERIVED = {"IfcOpeningElement", "IfcSpace"}
FILLS = {"IfcDoor": "Дверь", "IfcWindow": "Окно"}
KINDS = {
    "IfcWall": "Стена",
    "IfcFooting": "Фундамент",
    "IfcSlab": "Плита",
    "IfcRoof": "Кровля",
    "IfcCovering": "Покрытие",
    **FILLS,
}
TOWARDS = {(0, 1): "к востоку", (0, -1): "к западу", (1, 1): "к северу", (1, -1): "к югу"}

Reading = dict[str, Any]
Element = dict[str, Any]


class BaseReturnError(RuntimeError):
    """The file cannot be accepted or read; the text is for the person at the screen."""


def read(ifc: Path, cad_python: Path, timeout_s: int = 180) -> Reading:
    """One file as plain data: elements, holes, parts."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "reading.json"
        try:
            subprocess.run(  # noqa: S603 — our own worker, fixed arguments
                [str(cad_python), str(WORKER), str(ifc), str(out)],
                check=True,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            detail = getattr(exc, "stderr", "") or str(exc)
            raise BaseReturnError(f"Файл не читается как IFC: {detail.strip()[-300:]}") from exc
        reading: Reading = json.loads(out.read_text(encoding="utf-8"))
    return reading


def table(repo_root: Path) -> dict[str, dict[str, str]]:
    """The table of sizes as record → field → value."""
    return _table_of(repo_root / TABLE)


def _table_of(path: Path) -> dict[str, dict[str, str]]:
    rows: dict[str, dict[str, str]] = {}
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.reader(fh, delimiter=";"):
            if len(row) >= 3 and row[0] and row[0] != "запись":
                rows.setdefault(row[0], {})[row[1]] = row[2]
    return rows


# --- comparing two readings ----------------------------------------------------------


def _named(reading: Reading) -> tuple[dict[str, Element], list[str]]:
    """Elements that have a body, by name; names met more than once."""
    out: dict[str, Element] = {}
    twice: list[str] = []
    for e in reading["elements"]:
        if "box" not in e or not e["name"]:
            continue
        if e["name"] in out:
            twice.append(e["name"])
        else:
            out[e["name"]] = e
    return out, twice


def _axis(e: Element) -> int:
    """0 when the element runs along x, 1 along y."""
    if e.get("along") in ("x", "y"):
        return "xy".index(e["along"])
    b = e["box"]
    return 0 if b[3] - b[0] >= b[4] - b[1] else 1


def _num(value: str | None) -> int | None:
    try:
        return round(float(str(value).replace(",", ".")))
    except (TypeError, ValueError):
        return None


def _mm(value: int) -> str:
    return f"{value} мм".replace("-", "−")


def _rooms_near(plan: dict[str, Any] | None, rect: list[int], pad: int = 30) -> list[str]:
    """Names of the rooms a rectangle of the plan touches."""
    x0, y0, x1, y1 = rect[0] - pad, rect[1] - pad, rect[2] + pad, rect[3] + pad
    names = []
    for room in base_plan.rooms(plan or {}):
        rx0, ry0, rx1, ry1 = room["rect"]
        if rx0 < x1 and x0 < rx1 and ry0 < y1 and y0 < ry1:
            names.append(str(room["name"]))
    return names


class _Changes:
    """Changes gathered element by element, in the order they were first met."""

    def __init__(self, tbl: dict[str, dict[str, str]], plan: dict[str, Any] | None) -> None:
        self.tbl, self.plan = tbl, plan
        self.items: dict[str, dict[str, Any]] = {}
        #: Where an element stood in the base (x0, y0, x1, y1): names the rooms in its title.
        self.places: dict[str, list[int]] = {}

    def of(self, e: Element) -> dict[str, Any]:
        name = e["name"]
        place = self.places.get(name)
        if name not in self.items:
            kind = KINDS.get(e["cls"], "Элемент")
            if e["cls"] == "IfcWall" and "перегородка" in self.tbl.get(name, {}).get("тип", ""):
                kind = "Перегородка"
            rooms = _rooms_near(self.plan, place)[:4] if place else []
            title = f"{kind} {name}" + (f" — {', '.join(rooms)}" if rooms else "")
            self.items[name] = {"name": name, "title": title, "lines": [], "table": [], "needs": []}
        return self.items[name]

    def row(self, e: Element, record: str | None, field: str, delta: int) -> None:
        """The table row a change rewrites: its value moved by the measured difference."""
        was = _num(self.tbl.get(record or "", {}).get(field))
        if record and was is not None:
            self.of(e)["table"].append(
                {"record": record, "field": field, "was": str(was), "now": str(was + delta)}
            )


def _opening_record(tbl: dict[str, dict[str, str]], element: str) -> tuple[str, str] | None:
    """The opening's record of the table and the wall it is cut in."""
    for record, fields in tbl.items():
        if fields.get("элемент") == element and "_Opening_" in record:
            return record, record.split("_Opening_")[0]
    return None


def _hole_at(holes: list[list[int]], a0: int, a1: int) -> list[int] | None:
    """The hole that covers more than half of a stretch along the wall."""
    for h in holes:
        if min(h[1], a1) - max(h[0], a0) > 0.5 * (a1 - a0):
            return h
    return None


def _same(h: list[int], other: list[int]) -> bool:
    return all(abs(x - y) <= TOL for x, y in zip(h, other, strict=True))


def _differs(box: list[int], other: list[int]) -> bool:
    return not _same(box, other)


def _fills(ch: _Changes, old: dict[str, Element], new: dict[str, Element]) -> None:
    """Doors and windows: place along the wall, size, level, and the hole they sit in."""
    for name, o in old.items():
        n = new.get(name)
        if n is None or o["cls"] not in FILLS:
            continue
        found = _opening_record(ch.tbl, name)
        record, wall = found if found else (None, "")
        wall_old, wall_new = old.get(wall), new.get(wall)
        a = _axis(wall_old) if wall_old else 1 - _axis(o)
        c = 1 - a
        ob, nb = o["box"], n["box"]
        width_was, width = ob[a + 3] - ob[a], nb[a + 3] - nb[a]
        height_was, height = ob[5] - ob[2], nb[5] - nb[2]
        along, bottom = nb[a] - ob[a], nb[2] - ob[2]
        wall_shift = wall_new["box"][c] - wall_old["box"][c] if wall_old and wall_new else 0
        across = nb[c] - ob[c] - wall_shift
        place = [ob[0], ob[1], ob[3], ob[4]]
        if wall_old:
            place[c], place[c + 2] = wall_old["box"][c], wall_old["box"][c + 3]
        ch.places[name] = place
        if abs(along) > TOL:
            ch.of(n)["lines"].append(
                f"Сдвиг вдоль стены на {_mm(abs(along))} {TOWARDS[a, 1 if along > 0 else -1]}."
            )
            ch.row(n, record, "привязка", along)
        if abs(width - width_was) > TOL:
            ch.of(n)["lines"].append(f"Ширина была {_mm(width_was)}, стала {_mm(width)}.")
            ch.row(n, record, "ширина", width - width_was)
        if abs(bottom) > TOL:
            ch.of(n)["lines"].append(
                f"Низ {'ниже' if bottom < 0 else 'выше'} на {_mm(abs(bottom))}."
            )
            ch.row(n, record, "низ", bottom)
        if abs(height - height_was) > TOL:
            ch.of(n)["lines"].append(f"Высота была {_mm(height_was)}, стала {_mm(height)}.")
            ch.row(n, record, "высота", height - height_was)
        out = (
            max(wall_new["box"][c] - nb[c], nb[c + 3] - wall_new["box"][c + 3], 0)
            if wall_new
            else 0
        )
        if out > TOL:
            ch.of(n)["lines"].append(
                f"Выступает из стены {wall} на {_mm(out)}: поправьте в модели, "
                "на размеры в таблице это не влияет."
            )
        elif abs(across) > TOL and name in ch.items:
            ch.of(n)["lines"].append(
                f"Смещение поперёк стены на {_mm(abs(across))} "
                f"{TOWARDS[c, 1 if across > 0 else -1]}: на размеры в таблице не влияет."
            )
        if not (wall_old and wall_new):
            continue
        holes_was, holes = wall_old.get("holes", []), wall_new.get("holes", [])
        hole = _hole_at(holes, nb[a], nb[a + 3])
        touched = name in ch.items or not all(any(_same(h, w) for w in holes_was) for h in holes)
        if hole is None:
            if touched:
                ch.of(n)["lines"].append(f"В стене {wall} под этим местом нет отверстия.")
            continue
        fits = abs(hole[0] - nb[a]) <= TOL and abs(hole[1] - nb[a + 3]) <= TOL
        if not fits and touched:
            ch.of(n)["lines"].append(
                f"Отверстие в стене {wall} шириной {_mm(hole[1] - hole[0])} не совпадает "
                f"с этим местом: разница {_mm(abs(hole[0] - nb[a]))} с одной стороны "
                f"и {_mm(abs(hole[1] - nb[a + 3]))} с другой."
            )
        elif fits and (abs(along) > TOL or abs(width - width_was) > TOL):
            ch.of(n)["lines"].append(f"Отверстие в стене {wall} перенесено туда же.")
        hole_was = _hole_at(holes_was, ob[a], ob[a + 3])
        free_was = hole_was[3] - ob[5] if hole_was else 0
        free = hole[3] - nb[5]
        if free >= GAP_MIN and free - free_was > TOL:
            entry = ch.of(n)
            entry["lines"].append(
                f"Над этим местом в стене свободное отверстие {hole[1] - hole[0]} × {free} мм: "
                "окна или форточки в файле там нет."
            )
            low = _num(ch.tbl.get(record or "", {}).get("низ"))
            level = "" if low is None else f", низ {_mm(low + bottom + height)} от пола"
            entry["needs"].append(
                "Если это форточка, в таблицу добавится новый проём: "
                f"ширина {_mm(hole[1] - hole[0])}, высота {_mm(free)}{level}."
            )


def _fills_over(new: dict[str, Element], e: Element, hole: list[int]) -> list[str]:
    """Doors and windows that stand at a hole of a wall or over a notch of a footing."""
    a = _axis(e)
    c = 1 - a
    eb = e["box"]
    names = []
    for f in new.values():
        fb = f["box"]
        if f["cls"] not in FILLS or fb[c + 3] < eb[c] - 300 or fb[c] > eb[c + 3] + 300:
            continue
        if min(hole[1], fb[a + 3]) - max(hole[0], fb[a]) > 0.5 * (hole[1] - hole[0]):
            names.append(str(f["name"]))
    return names


def _bodies(ch: _Changes, old: dict[str, Element], new: dict[str, Element]) -> None:
    """Walls, footings, slabs and the rest: where they stand, their size, their holes."""
    for name, o in old.items():
        n = new.get(name)
        if n is None or o["cls"] in FILLS or o["cls"] in DERIVED:
            continue
        a = _axis(o)
        c = 1 - a
        ob, nb = o["box"], n["box"]
        explained = False
        if o["cls"] == "IfcWall":
            ch.places[name] = [ob[0], ob[1], ob[3], ob[4]]
            near, far = nb[c] - ob[c], nb[c + 3] - ob[c + 3]
            if abs(near) > TOL and abs(near - far) <= TOL:
                ch.of(n)["lines"].append(
                    f"Сдвиг на {_mm(abs(near))} {TOWARDS[c, 1 if near > 0 else -1]}."
                )
                ch.row(n, name, "координата", near)
            elif abs(near) > TOL or abs(far) > TOL:
                ch.of(n)["lines"].append(
                    f"Толщина была {_mm(ob[c + 3] - ob[c])}, стала {_mm(nb[c + 3] - nb[c])}."
                )
                ch.of(n)["needs"].append("Толщину в таблице задаёт тип стены: скажите, какой.")
            length_was, length = ob[a + 3] - ob[a], nb[a + 3] - nb[a]
            if abs(length - length_was) > TOL:
                ch.of(n)["lines"].append(f"Длина была {_mm(length_was)}, стала {_mm(length)}.")
            if abs(nb[2] - ob[2]) > TOL or abs(nb[5] - ob[5]) > TOL:
                ch.of(n)["lines"].append(
                    f"Низ и верх были {ob[2]} и {ob[5]}, стали {nb[2]} и {nb[5]} мм."
                )
                ch.of(n)["needs"].append("Высоты стен в таблице общие для дома: нужна ваша цифра.")
            explained = True
        if o["cls"] == "IfcSlab" and o.get("parts") and n.get("parts"):
            explained = _slab(ch, o, n)
        if "holes" in o and "holes" in n:
            _holes(ch, o, n, new)
        if not explained and _differs(ob, nb):
            size_was = " × ".join(str(ob[i + 3] - ob[i]) for i in range(3))
            size = " × ".join(str(nb[i + 3] - nb[i]) for i in range(3))
            shift = ", ".join(str(nb[i] - ob[i]) for i in range(3)).replace("-", "−")
            ch.of(n)["lines"].append(
                f"Габариты были {size_was} мм, стали {size} мм; сдвиг угла ({shift}) мм."
            )
            ch.of(n)["needs"].append("В таблице обмеров этого размера нет: нужна доработка сборки.")


def _holes(ch: _Changes, o: Element, n: Element, new: dict[str, Element]) -> None:
    """Holes that appeared with no door or window in them; notches of a footing."""
    for hole in n["holes"]:
        if any(_same(hole, was) for was in o["holes"]):
            continue
        size = f"{hole[1] - hole[0]} × {hole[3] - hole[2]} мм"
        over = _fills_over(new, n, hole)
        if n["cls"] == "IfcFooting":
            under = f" под {', '.join(over)}" if over else ""
            ch.of(n)["lines"].append(f"Вырез {size} сверху{under}.")
            ch.of(n)["needs"].append(
                "В таблице обмеров вырезов в фундаменте нет: нужна доработка сборки дома."
            )
        elif not over:
            ch.of(n)["lines"].append(
                f"Новое отверстие {size} без двери и окна, "
                f"низ на {_mm(hole[2] - n['box'][2])} от низа стены."
            )
            ch.of(n)["needs"].append("Скажите, что в нём: дверь, окно или открытый проём.")


def _slab(ch: _Changes, o: Element, n: Element) -> bool:
    """Parts of a floor slab whose levels changed; True when every part was matched."""
    matched = True
    for part in o["parts"]:
        rect = [part[0], part[1], part[3], part[4]]
        now = next(
            (
                p
                for p in n["parts"]
                if all(
                    abs(x - y) <= TOL for x, y in zip(rect, [p[0], p[1], p[3], p[4]], strict=True)
                )
            ),
            None,
        )
        if now is None:
            matched = False
            continue
        top, low = now[5] - part[5], now[2] - part[2]
        if abs(top) <= TOL and abs(low) <= TOL:
            continue
        rooms = _rooms_near(ch.plan, rect, pad=-30)
        where = (
            f"в помещении «{rooms[0]}»"
            if len(rooms) == 1
            else f"на участке {rect[2] - rect[0]} × {rect[3] - rect[1]} мм"
        )
        ch.of(n)["lines"].append(
            f"Пол {where}: верх {'ниже' if top < 0 else 'выше'} на {_mm(abs(top))}, "
            f"толщина была {_mm(part[5] - part[2])}, стала {_mm(now[5] - now[2])}."
        )
        ch.of(n)["needs"].append(
            "В таблице обмеров нет уровня пола по помещениям: нужна доработка сборки дома."
        )
    return matched and len(o["parts"]) == len(n["parts"])


def compare(
    base: Reading,
    returned: Reading,
    tbl: dict[str, dict[str, str]],
    plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Checks of the returned file and its changes against the base, in plain words."""
    old, _ = _named(base)
    new, twice = _named(returned)
    kept = [name for name in old if name in new]
    checks: list[dict[str, Any]] = []
    program = returned.get("program") or "не названа"
    checks.append(
        {
            "ok": True,
            "text": f"Файл читается: {returned.get('schema', 'IFC')}, программа: {program}.",
        }
    )
    wanted = [name for name, e in old.items() if e["cls"] not in DERIVED]
    found = [name for name in wanted if name in new]
    checks.append(
        {
            "ok": bool(found),
            "text": f"Имена сохранены: по именам найдено {len(found)} из {len(wanted)} "
            "элементов основы.",
        }
    )
    retyped = [
        f"{name}: {old[name]['cls']} → {new[name]['cls']}"
        for name in kept
        if old[name]["cls"] != new[name]["cls"]
    ]
    checks.append(
        {
            "ok": not retyped,
            "text": "Типы элементов сохранены."
            if not retyped
            else "У элементов сменился тип: " + "; ".join(retyped) + ".",
        }
    )
    if set(twice) & set(old):
        checks.append(
            {
                "ok": False,
                "text": "Имя встречается дважды, сравнивается первый: "
                + ", ".join(sorted(set(twice) & set(old)))
                + ".",
            }
        )
    shifts = Counter(
        tuple(new[name]["box"][i] - old[name]["box"][i] for i in range(3)) for name in kept
    )
    shift, count = shifts.most_common(1)[0] if shifts else ((0, 0, 0), 0)
    moved = any(abs(s) > TOL for s in shift) and count >= 0.8 * len(kept)
    checks.append(
        {
            "ok": not moved,
            "text": "Дом стоит на своём месте: общий ноль и миллиметры не тронуты."
            if not moved
            else "Дом сдвинут целиком на ({}, {}, {}) мм: верните его на место и выгрузите "
            "файл ещё раз, иначе правки не отличить от сдвига.".format(*shift).replace("-", "−"),
        }
    )
    ch = _Changes(tbl, plan)
    if not moved:
        _fills(ch, old, new)
        _bodies(ch, old, new)
    missing = [
        {"name": name, "kind": KINDS.get(old[name]["cls"], "Элемент")}
        for name in wanted
        if name not in new
    ]
    derived = Counter(
        e["cls"] for name, e in old.items() if e["cls"] in DERIVED and name not in new
    )
    outside = Counter(
        e["name"] or e["cls"] for e in returned["elements"] if "box" in e and e["name"] not in old
    )
    return {
        "checks": checks,
        "changes": list(ch.items.values()),
        "missing": missing,
        "derived_absent": {
            "openings": derived.get("IfcOpeningElement", 0),
            "spaces": derived.get("IfcSpace", 0),
        },
        "outside": [{"name": name, "count": count} for name, count in sorted(outside.items())],
    }


# --- what the rooms become ------------------------------------------------------------


def _rewrite(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open(newline="", encoding="utf-8") as fh:
        lines = list(csv.reader(fh, delimiter=";"))
    want = {(r["record"], r["field"]): r["now"] for r in rows}
    for line in lines:
        if len(line) >= 3 and (line[0], line[1]) in want:
            line[2] = want[line[0], line[1]]
    with path.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh, delimiter=";", lineterminator="\n").writerows(lines)


def rooms_after(
    repo_root: Path, cad_python: Path, rows: list[dict[str, str]], timeout_s: int = 120
) -> tuple[list[dict[str, Any]], str]:
    """Rooms whose clear size changes with the rows, and what the table refuses of them.

    Tried on a copy of the table's reader: the object's table is not touched. The rooms
    follow from where the walls stand, so they are shown even when the table's own rules
    refuse another row (a door lower than the floor); that refusal is returned as text.
    """
    if not rows:
        return [], ""
    walls = [r for r in rows if r["field"] == "координата"]
    refused = ""
    with tempfile.TemporaryDirectory() as tmp:
        engine = Path(tmp) / "scripts"
        shutil.copytree(
            repo_root / base_plan.ENGINE, engine, ignore=shutil.ignore_patterns("__pycache__")
        )
        path = engine / "freecad" / TABLE.name
        was = _plan_of(engine, cad_python, timeout_s)
        _rewrite(path, walls)
        now = _plan_of(engine, cad_python, timeout_s)
        if len(walls) < len(rows):
            _rewrite(path, rows)
            try:
                _plan_of(engine, cad_python, timeout_s)
            except BaseReturnError as exc:
                refused = str(exc)
    by_number = {int(r["number"]): r for r in now.get("rooms", [])}
    out = []
    for room in base_plan.rooms(was):
        after = by_number.get(int(room["number"]))
        if after is None or _size(room) == _size(after):
            continue
        out.append(
            {
                "number": int(room["number"]),
                "name": str(room["name"]),
                "was": _size(room),
                "now": _size(after),
            }
        )
    return out, refused


def _size(room: dict[str, Any]) -> dict[str, Any]:
    x0, y0, x1, y1 = room["rect"]
    return {"x": round(x1 - x0), "y": round(y1 - y0), "area_m2": room["area_m2"]}


def _plan_of(engine: Path, cad_python: Path, timeout_s: int) -> dict[str, Any]:
    out = engine.parent / "plan.json"
    try:
        subprocess.run(  # noqa: S603 — our own worker, fixed arguments
            [str(cad_python), str(base_plan.WORKER), str(out), str(engine)],
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        detail = (getattr(exc, "stderr", "") or str(exc)).strip().splitlines() or [""]
        reason = detail[-1].removeprefix("ValueError: ")[:300]
        raise BaseReturnError(
            f"Таблица обмеров такие значения сейчас не принимает: {reason}"
        ) from exc
    plan: dict[str, Any] = json.loads(out.read_text(encoding="utf-8"))
    return plan


# --- accepting a file -----------------------------------------------------------------


def check(repo_root: Path, cad_python: Path, ifc: Path) -> dict[str, Any]:
    """A returned file against the base as it stands now; nothing is stored."""
    base = repo_root / BASE
    if not base.is_file():
        raise BaseReturnError("Основы дома на сервере нет: сравнить не с чем.")
    try:
        plan: dict[str, Any] | None = base_plan.load(repo_root)
    except base_plan.BasePlanError:
        plan = None
    tbl = table(repo_root)
    difference = compare(read(base, cad_python), read(ifc, cad_python), tbl, plan)
    rows = [row for change in difference["changes"] for row in change["table"]]
    try:
        difference["rooms"], difference["table_note"] = rooms_after(repo_root, cad_python, rows)
    except BaseReturnError as exc:
        difference["rooms"], difference["table_note"] = [], str(exc)
    difference["base_sha256"] = hashlib.sha256(base.read_bytes()).hexdigest()
    return difference


def accept(
    repo_root: Path, cad_python: Path, filename: str, content: bytes, by: str
) -> dict[str, Any]:
    """Keep a returned file with its difference from the base; the base is not changed."""
    name = Path(filename).name
    if Path(name).suffix.lower() != ".ifc":
        raise BaseReturnError("Основа принимается файлом IFC: выгрузите модель в этом формате.")
    if len(content) > MAX_BYTES:
        raise BaseReturnError("Файл больше 64 МБ: основа дома такой не бывает, проверьте выгрузку.")
    if not content.lstrip().startswith(b"ISO-10303-21"):
        raise BaseReturnError("Это не файл IFC: в нём нет заголовка формата.")
    with tempfile.TemporaryDirectory() as tmp:
        incoming = Path(tmp) / "returned.ifc"
        incoming.write_bytes(content)
        difference = check(repo_root, cad_python, incoming)
    root = repo_root / RETURNS
    root.mkdir(parents=True, exist_ok=True)
    number = max((int(p.name) for p in root.iterdir() if p.name.isdigit()), default=0)
    while True:
        number += 1
        try:
            (root / str(number)).mkdir()
            break
        except FileExistsError:
            continue
    folder = root / str(number)
    (folder / name).write_bytes(content)
    difference.update(
        number=number,
        file=name,
        by=by,
        at=datetime.now(UTC).isoformat(timespec="seconds"),
        sha256=hashlib.sha256(content).hexdigest(),
    )
    (folder / "difference.json").write_text(
        json.dumps(difference, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return difference


def load(repo_root: Path, number: int) -> dict[str, Any]:
    path = repo_root / RETURNS / str(number) / "difference.json"
    if not path.is_file():
        raise BaseReturnError("Такого возврата основы нет.")
    record: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return record


def listing(repo_root: Path) -> list[dict[str, Any]]:
    """Returned files, the latest first."""
    root = repo_root / RETURNS
    numbers = (
        sorted((int(p.name) for p in root.iterdir() if p.name.isdigit()), reverse=True)
        if root.is_dir()
        else []
    )
    out = []
    for number in numbers:
        try:
            out.append(load(repo_root, number))
        except (BaseReturnError, ValueError):
            continue
    return out


def file_of(repo_root: Path, number: int) -> Path:
    record = load(repo_root, number)
    return repo_root / RETURNS / str(number) / str(record["file"])


def text(difference: dict[str, Any]) -> str:
    """The difference as a person reads it."""
    lines = ["Приём файла:"]
    lines += [f"  {'да ' if c['ok'] else 'НЕТ'} {c['text']}" for c in difference["checks"]]
    lines.append("")
    lines.append("Было → стало:" if difference["changes"] else "Отличий от основы нет.")
    for change in difference["changes"]:
        lines.append(f"  {change['title']}")
        lines += [f"    {line}" for line in change["lines"]]
        lines += [
            f"    таблица: {r['record']}; {r['field']}: {r['was']} → {r['now']}"
            for r in change["table"]
        ]
        lines += [f"    нужно: {need}" for need in change["needs"]]
    if difference.get("rooms"):
        lines += ["", "Помещения в чистоте, когда стены встанут по-новому:"]
        for room in difference["rooms"]:
            w, n = room["was"], room["now"]
            lines.append(
                f"  {room['number']}. {room['name']}: {w['x']} × {w['y']} мм, {w['area_m2']} м² → "
                f"{n['x']} × {n['y']} мм, {n['area_m2']} м²"
            )
    if difference.get("table_note"):
        lines += ["", difference["table_note"]]
    if difference["missing"]:
        lines += ["", "В файле нет элементов основы:"]
        lines += [f"  {m['kind']} {m['name']}" for m in difference["missing"]]
    absent = difference["derived_absent"]
    if absent["openings"] or absent["spaces"]:
        lines += [
            "",
            f"В файле нет объёмов отверстий ({absent['openings']}) и помещений "
            f"({absent['spaces']}). Для приёма они не нужны: отверстия читаются из стен, "
            "помещения считаются из таблицы.",
        ]
    if difference["outside"]:
        lines += ["", "Объекты не из основы, в сравнение не входят:"]
        lines += [f"  {o['name']} × {o['count']}" for o in difference["outside"]]
    return "\n".join(lines)
