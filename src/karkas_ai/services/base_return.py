"""A base file a person returned from their own editor: accepted, compared, worded.

The owner edits the house in SketchUp and returns an IFC. `scripts/base_return_worker.py`
(CAD runtime Python) reads the base model and the returned file the same way: elements by
name with their boxes, the holes of walls and footings, the parts of slabs. `compare`
turns the two readings into what a person asked for: checks of the file against the
package standard («Приём»), the changes «было → стало» element by element, and the rows
of the table of sizes each change would rewrite. A returned file is kept with its
difference in `02_WORK_IN_PROGRESS/base_returns/` (outside Git) and changes nothing by
itself: `apply` writes its rows into the table and rebuilds the house in one transaction,
a step of its own that needs the word of the one who leads the object.

The file a person gets carries plain names (`scripts/base_export_worker.py`: `Дверь 03 ·
Котельная — улица`, a floor per zone); `_as_base` brings them back to the base's own.

Frame: millimetres, x east, y north, zero where the base has it.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from karkas_ai.services import base_export, base_plan
from karkas_ai.services.eh_table_service import refresh_eh_derived_artifacts

RETURNS = Path("02_WORK_IN_PROGRESS/base_returns")
BASE = Path("01_BASE_GEOMETRY/dream_home.ifc")
TABLE = base_plan.ENGINE / "freecad" / "eh_table.csv"
WORKER = Path(__file__).resolve().parents[3] / "scripts" / "base_return_worker.py"
FLOOR = "уровень пола"  # a room's clean floor against the house's, mm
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


#: First word of a plain name → the base's name before the number.
_PLAIN = {
    "Стена": "EH_E1_Wall_",
    "Перегородка": "EH_E1_Partition_",
    "Окно": "EH_E1_Window_",
    "Дверь": "EH_E1_Door_",
    "Фундамент": "EH_F0_Footing_",
    "Стенка под кровлей": "EH_R_Wall_",
}
_WHOLE = {
    "Перекрытие": "EH_E1_Slab_02",
    "Кровля": "EH_R_Roof_01",
    "Подшивка карниза": "EH_R_Soffit_01",
}
#: Given out in pieces (a floor per zone, a ceiling per room), one element in the base.
_PIECES = {"Пол": "EH_E1_Slab_01", "Потолок": "EH_E1_Ceiling_01"}


def _base_name(name: str) -> str | None:
    """The base's name behind a plain one: by its first words and number."""
    if name in _WHOLE:
        return _WHOLE[name]
    m = re.match(r"^(\D+?) (\d\d)\b", name)
    return _PLAIN[m[1]] + m[2] if m and m[1] in _PLAIN else None


def said(name: str) -> str:
    """An element of the base as the person's file names it; its own name when it has none."""
    for table in (_WHOLE, _PIECES):
        for plain, code in table.items():
            if name == code:
                return plain
    for plain, code in _PLAIN.items():
        if name.startswith(code):
            return f"{plain} {name[len(code) :]}"
    return name


def _quoted(name: str) -> str:
    plain = said(name)
    return name if plain == name else f"«{plain}»"


def _as_base(returned: Reading, base: Reading) -> Reading:
    """The returned file under the base's names: by GlobalId, else by the plain name.

    The pieces of the floor and of the ceiling are put together into the one element they
    are in the base. A file with the base's own names goes through unchanged.
    """
    by_gid = {e["gid"]: e["name"] for e in base["elements"] if e.get("gid")}
    known = {e["name"] for e in base["elements"]}
    out: list[Element] = []
    pieces: dict[str, list[Element]] = {}
    taken = {e["name"] for e in returned["elements"] if e["name"] in known}
    for e in returned["elements"]:
        m = re.match(r"^(\D+?) \d\d\b", e["name"])
        if m and m[1] in _PIECES and "box" in e:
            pieces.setdefault(_PIECES[m[1]], []).append(e)
            continue
        name = e["name"] if e["name"] in known else by_gid.get(e.get("gid", ""))
        if name is None or (name != e["name"] and name in taken):  # a copy keeps its own name
            name = _base_name(e["name"])
        if name is None or (name != e["name"] and name in taken):
            out.append(e)
            continue
        taken.add(name)
        out.append({**e, "name": name})
    for name, found in pieces.items():
        boxes = [e["box"] for e in found]
        whole = [min(b[i] for b in boxes) for i in range(3)]
        whole += [max(b[i] for b in boxes) for i in range(3, 6)]
        merged: Element = {"cls": found[0]["cls"], "name": name, "gid": "", "box": whole}
        if found[0]["cls"] == "IfcSlab":
            merged["parts"] = sorted(boxes)
        out.append(merged)
    return {**returned, "elements": out}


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
            plain = said(name)
            title = (f"{kind} {name}" if plain == name else plain) + (
                f" — {', '.join(rooms)}" if rooms else ""
            )
            self.items[name] = {
                "name": name,
                "title": title,
                "lines": [],
                "table": [],
                "new_opening": [],
                "needs": [],
            }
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
                f"Выступает из стены {_quoted(wall)} на {_mm(out)}: поправьте в модели, "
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
                ch.of(n)["lines"].append(f"В стене {_quoted(wall)} под этим местом нет отверстия.")
            continue
        fits = abs(hole[0] - nb[a]) <= TOL and abs(hole[1] - nb[a + 3]) <= TOL
        if not fits and touched:
            ch.of(n)["lines"].append(
                f"Отверстие в стене {_quoted(wall)} шириной {_mm(hole[1] - hole[0])} не совпадает "
                f"с этим местом: разница {_mm(abs(hole[0] - nb[a]))} с одной стороны "
                f"и {_mm(abs(hole[1] - nb[a + 3]))} с другой."
            )
        elif fits and (abs(along) > TOL or abs(width - width_was) > TOL):
            ch.of(n)["lines"].append(f"Отверстие в стене {_quoted(wall)} перенесено туда же.")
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
            offset = _num(ch.tbl.get(record or "", {}).get("привязка"))
            level = "" if low is None else f", низ {_mm(low + bottom + height)} от пола"
            entry["needs"].append(
                "Если это форточка, в таблицу добавится новый проём: "
                f"ширина {_mm(hole[1] - hole[0])}, высота {_mm(free)}{level}."
            )
            if low is not None and offset is not None:
                entry["new_opening"] = _window_rows(
                    ch.tbl,
                    wall,
                    offset + along + hole[0] - nb[a],
                    hole[1] - hole[0],
                    free,
                    low + bottom + height,
                )


def _window_rows(
    tbl: dict[str, dict[str, str]], wall: str, offset: int, width: int, height: int, low: int
) -> list[dict[str, str]]:
    """Rows of a window the table does not have yet, under the next free numbers."""
    openings = [int(r[-2:]) for r in tbl if r.startswith(wall + "_Opening_")]
    windows = [int(f["элемент"][-2:]) for f in tbl.values() if "_Window_" in f.get("элемент", "")]
    record = f"{wall}_Opening_{max(openings, default=0) + 1:02d}"
    element = f"{wall.rsplit('_', 2)[0]}_Window_{max(windows, default=0) + 1:02d}"
    values = {
        "привязка": str(offset),
        "ширина": str(width),
        "высота": str(height),
        "низ": str(low),
        "заполнение": "окно",
        "элемент": element,
    }
    return [{"record": record, "field": f, "was": "", "now": v} for f, v in values.items()]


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
            under = f" под {', '.join(_quoted(f) for f in over)}" if over else ""
            ch.of(n)["lines"].append(f"Вырез {size} сверху{under}.")
            fits = [
                f
                for f in over
                if abs(new[f]["box"][2] - hole[2]) <= TOL
                and abs(new[f]["box"][_axis(n)] - hole[0]) <= TOL
                and abs(new[f]["box"][_axis(n) + 3] - hole[1]) <= TOL
            ]
            if fits:
                ch.of(n)["lines"].append(
                    "Вырез точно под дверью: сборка дома сделает его сама по низу двери."
                )
            else:
                ch.of(n)["needs"].append(
                    "Вырез не совпадает с дверью над ним, а в таблице своего места у него нет."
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
        if len(rooms) != 1 or abs(top - low) > TOL:
            ch.of(n)["needs"].append(
                "Таблица знает один уровень пола на помещение и одну толщину на дом: "
                "скажите словами, что здесь сделано."
            )
            continue
        number = next(r["number"] for r in base_plan.rooms(ch.plan or {}) if r["name"] == rooms[0])
        record = f"EH_E1_Space_{int(number):02d}"
        was = _num(ch.tbl.get(record, {}).get(FLOOR)) or 0
        ch.of(n)["table"].append(
            {"record": record, "field": FLOOR, "was": str(was), "now": str(was + top)}
        )
    return matched and len(o["parts"]) == len(n["parts"])


def compare(
    base: Reading,
    returned: Reading,
    tbl: dict[str, dict[str, str]],
    plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Checks of the returned file and its changes against the base, in plain words."""
    returned = _as_base(returned, base)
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


# --- the rest of the plot -------------------------------------------------------------


def _split_plot(
    returned: Reading, base: Reading, given: Reading
) -> tuple[Reading, list[Element], list[Element]]:
    """A returned file of the whole plot: the house; what stood around it; what stands now.

    `given` is the plot as it was given out. An object is of the plot by its GlobalId, or by
    a name only one object of the plot has.
    """
    house = {e["gid"] for e in base["elements"] if e.get("gid")}
    around = [
        e
        for e in given["elements"]
        if "box" in e
        and e["gid"] not in house
        and not _base_name(e["name"])
        and not re.match(rf"^({'|'.join(_PIECES)}) \d\d\b", e["name"])
    ]
    ids = {e["gid"] for e in around}
    names = {n for n, count in Counter(e["name"] for e in around).items() if count == 1}
    mine: list[Element] = []
    rest: list[Element] = []
    for e in returned["elements"]:
        of_plot = "box" in e and (e.get("gid") in ids or e["name"] in names)
        (mine if of_plot else rest).append(e)
    return {**returned, "elements": rest}, around, mine


def compare_plot(given: list[Element], returned: list[Element]) -> dict[str, Any]:
    """What was moved, resized, copied or taken away around the house, in words.

    A file with none of the plot's objects is a file of the house alone: nothing is said of
    the plot then, instead of calling all of it removed.
    """
    if not returned:
        return {"objects": 0, "changes": [], "missing": []}
    by_gid: dict[str, list[Element]] = {}
    by_name: dict[str, list[Element]] = {}
    for e in returned:
        by_gid.setdefault(e.get("gid", ""), []).append(e)
        by_name.setdefault(e["name"], []).append(e)

    def far(a: Element, b: Element) -> int:
        return sum(abs(x - y) for x, y in zip(a["box"], b["box"], strict=True))

    changes: list[dict[str, Any]] = []
    missing: list[str] = []
    used: set[int] = set()
    for o in given:
        found = by_gid.get(o["gid"]) or by_name.get(o["name"]) or []
        found = [e for e in found if id(e) not in used]
        if not found:
            missing.append(o["name"])
            continue
        n = min(found, key=lambda e: far(o, e))  # a copy may carry the id of its original
        used.add(id(n))
        lines = _moved(o["box"], n["box"])
        if lines:
            changes.append({"name": o["name"], "lines": lines})
    changes += [
        {"name": e["name"], "lines": ["Новый предмет: копия стоящего на участке."]}
        for e in returned
        if id(e) not in used
    ]
    return {"objects": len(used), "changes": changes, "missing": missing}


def _moved(was: list[int], now: list[int]) -> list[str]:
    size_was = [was[i + 3] - was[i] for i in range(3)]
    size_now = [now[i + 3] - now[i] for i in range(3)]
    if any(abs(a - b) > TOL for a, b in zip(size_was, size_now, strict=True)):
        a, b = (" × ".join(map(str, s)) for s in (size_was, size_now))
        return [f"Габариты были {a} мм, стали {b} мм."]
    steps = [now[i] - was[i] for i in range(3)]
    said_steps = [
        f"{_mm(abs(steps[i]))} {TOWARDS[i, 1 if steps[i] > 0 else -1]}"
        for i in (0, 1)
        if abs(steps[i]) > TOL
    ]
    if abs(steps[2]) > TOL:
        said_steps.append(f"{_mm(abs(steps[2]))} {'вверх' if steps[2] > 0 else 'вниз'}")
    return [f"Сдвиг на {', '.join(said_steps)}."] if said_steps else []


# --- what the rooms become ------------------------------------------------------------


def _rewrite(path: Path, rows: list[dict[str, str]], source: str = "проба") -> None:
    """Write the rows into a table of sizes; a record it does not have goes in after its kin.

    A changed value becomes a decision with its source; the row's note spoke of the former
    value, so that value takes its place. A new opening goes after the last one of its wall,
    a room's floor level at the end.
    """
    with path.open(newline="", encoding="utf-8") as fh:
        lines = list(csv.reader(fh, delimiter=";"))
    want = {(r["record"], r["field"]): r["now"] for r in rows}
    for line in lines:
        if len(line) >= 5 and (line[0], line[1]) in want:
            now = want.pop((line[0], line[1]))
            line[2:6] = [now, "решение", source, f"было {line[2]}"]
    fresh: dict[str, list[list[str]]] = {}
    for (record, field), value in want.items():
        fresh.setdefault(record, []).append([record, field, value, "решение", source, ""])
    for record, new in fresh.items():
        wall = record.split("_Opening_")[0] + "_Opening_"
        kin = [i for i, line in enumerate(lines) if line and line[0].startswith(wall)]
        at = kin[-1] + 1 if kin and "_Opening_" in record else len(lines)
        lines[at:at] = [[], *new]
    out = io.StringIO()
    csv.writer(out, delimiter=";", lineterminator="\n").writerows(lines)
    path.write_text(out.getvalue(), encoding="utf-8")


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
    house, returned = read(base, cad_python), read(ifc, cad_python)
    stood: list[Element] = []
    stands: list[Element] = []
    plot = repo_root / base_export.PLOT
    if plot.is_file():
        returned, stood, stands = _split_plot(returned, house, read(plot, cad_python))
    difference = compare(house, returned, tbl, plan)
    difference["plot"] = compare_plot(stood, stands)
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
    _store(repo_root, difference)
    return difference


def apply(
    repo_root: Path,
    freecad_cmd: Path,
    blender_cmd: Path,
    status_base_url: str,
    number: int,
    by: str,
    *,
    with_new_openings: bool = False,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Write a returned file's rows into the table of sizes and rebuild the house.

    The base model is locked: call this only on the word of the one who leads the object.
    The edit and the rebuild are one transaction, a failed rebuild leaves the table as it was.
    """
    record = load(repo_root, number)
    if record.get("applied"):
        raise BaseReturnError(f"Возврат {number} уже внесён в таблицу обмеров.")
    base = repo_root / BASE
    if record["base_sha256"] != hashlib.sha256(base.read_bytes()).hexdigest():
        raise BaseReturnError(
            "Основа с тех пор изменилась: сравните файл с ней заново, прежде чем вносить."
        )
    rows = [r for change in record["changes"] for r in change["table"]]
    if with_new_openings:
        rows += [r for change in record["changes"] for r in change.get("new_opening", [])]
    if not rows:
        raise BaseReturnError("Вносить нечего: файл не меняет ни одной строки таблицы.")
    day = str(record["at"])[:10]
    source = f"Владелец, правка в SketchUp: возврат {number}, {record['file']}, {day}"
    result = refresh_eh_derived_artifacts(
        repo_root=repo_root,
        freecad_cmd=freecad_cmd,
        blender_cmd=blender_cmd,
        status_base_url=status_base_url,
        progress_cb=progress_cb,
        before_rebuild=lambda: _rewrite(repo_root / TABLE, rows, source),
        bump_versions=True,
    )
    record["applied"] = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "by": by,
        "rows": rows,
        "base_sha256": hashlib.sha256(base.read_bytes()).hexdigest(),
    }
    _store(repo_root, record)
    return result


def _store(repo_root: Path, record: dict[str, Any]) -> None:
    path = repo_root / RETURNS / str(record["number"]) / "difference.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")


def compare_again(repo_root: Path, cad_python: Path, number: int) -> dict[str, Any]:
    """A kept file against the base and the table's rules as they stand now."""
    record = load(repo_root, number)
    if record.get("applied"):
        return record
    record.update(check(repo_root, cad_python, file_of(repo_root, number)))
    _store(repo_root, record)
    return record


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
        lines += [
            f"    новый проём: {r['record']}; {r['field']}: {r['now']}"
            for r in change.get("new_opening", [])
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
        for m in difference["missing"]:
            plain = said(m["name"])
            lines.append(f"  {m['kind']} {m['name']}" if plain == m["name"] else f"  {plain}")
    absent = difference["derived_absent"]
    if absent["openings"] or absent["spaces"]:
        lines += [
            "",
            f"В файле нет объёмов отверстий ({absent['openings']}) и помещений "
            f"({absent['spaces']}). Для приёма они не нужны: отверстия читаются из стен, "
            "помещения считаются из таблицы.",
        ]
    plot = difference.get("plot")
    if plot and plot["objects"]:
        lines += ["", f"Участок вокруг дома: узнано предметов {plot['objects']}."]
        lines += [f"  {c['name']}: {' '.join(c['lines'])}" for c in plot["changes"]]
        lines += [f"  {name}: в файле нет (убран или скрыт)." for name in plot["missing"]]
        if not plot["changes"] and not plot["missing"]:
            lines.append("  Отличий нет.")
    if difference["outside"]:
        lines += ["", "Объекты не из основы, в сравнение не входят:"]
        lines += [f"  {o['name']} × {o['count']}" for o in difference["outside"]]
    return "\n".join(lines)
