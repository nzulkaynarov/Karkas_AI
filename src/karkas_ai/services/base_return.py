"""A base file a person returned from their own editor: accepted, compared, worded.

The owner edits the house in SketchUp and returns an IFC. `scripts/base_return_worker.py`
(CAD runtime Python) reads the base model and the returned file the same way: elements by
name with their boxes, the holes of walls and footings, the parts of slabs. `compare`
turns the two readings into what a person asked for: checks of the file against the
package standard («Приём»), the changes «было → стало» element by element, and the rows
of the table of sizes each change would rewrite. A returned file is kept with its
difference in `02_WORK_IN_PROGRESS/base_returns/` (outside Git) and changes nothing by
itself: `apply` writes its rows into the table and rebuilds the house in one transaction,
a step of its own that needs the word of the one who leads the object. What stands around
the house (the other buildings, the yard, the fences) has no table of sizes: `compare_plot`
pairs it object by object and `apply` puts the edited bodies into the site model.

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
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from karkas_ai.services import base_export, base_plan
from karkas_ai.services.eh_table_service import (
    refresh_eh_derived_artifacts,
    refresh_plot_artifacts,
)
from scripts.run_dh_engine import resolve_freecad_python

RETURNS = Path("02_WORK_IN_PROGRESS/base_returns")
BASE = Path("01_BASE_GEOMETRY/dream_home.ifc")
TABLE = base_plan.ENGINE / "freecad" / "eh_table.csv"
WORKER = Path(__file__).resolve().parents[3] / "scripts" / "base_return_worker.py"
PLOT_WORKER = WORKER.with_name("plot_apply_worker.py")
FLOOR = "уровень пола"  # a room's clean floor against the house's, mm
MAX_BYTES = 64 * 1024 * 1024
TOL = 2  # mm: below this two readings of one size are the same size
SAME_COLOUR = 0.02  # SketchUp keeps a colour in 256 steps
UNNAMED = "Undefined"  # what SketchUp calls an object nobody named
YARD = "Двор и ограда"  # where a new object goes when the file does not say the building
#: What the portal calls an object the owner's own file calls otherwise (data, read anew).
PLOT_NAMES = Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/plot_names.csv")
#: The name SketchUp gives a component nobody named, before the name of its instance.
_NOBODY_NAMED = re.compile(r"^(?:Компонент|Component|Группа|Group)#\d+\s+")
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
    content = hashlib.sha256(ifc.read_bytes()).hexdigest()
    reading: Reading = json.loads(_reading(ifc, content, cad_python, timeout_s))
    return reading


@lru_cache(maxsize=8)
def _reading(ifc: Path, content: str, cad_python: Path, timeout_s: int) -> str:
    """The reading as text, kept while the file stays the same: the base is compared often."""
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
        return out.read_text(encoding="utf-8")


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


def _whole(parts: list[Element], name: str) -> Element:
    """Bodies nested in one object of an editor, as one object."""
    if len(parts) == 1:
        return {**parts[0], "name": name, "steps": [parts[0]["step"]]}
    area = sum(p["area"] for p in parts) or 1.0
    return {
        **parts[0],
        "name": name,
        "steps": [p["step"] for p in parts],
        "box": [min(p["box"][i] for p in parts) for i in range(3)]
        + [max(p["box"][i] for p in parts) for i in range(3, 6)],
        "area": round(area, 4),
        "middle": [sum(p["middle"][i] * p["area"] for p in parts) / area for i in range(3)],
        "colours": sorted({tuple(c) for p in parts for c in p["colours"]}),
    }


def _unparted(name: str) -> str:
    return re.sub(r", часть \d+$", "", name)


def _parts_as_one(given: list[Element], returned: list[Element]) -> list[Element]:
    """The parts of one thing as that thing, where the file holds it whole.

    A thing of two materials is given out as a body for each («…, часть 2»). An editor
    returns the bodies apart; an object's own file returns the thing as its author drew it.
    """
    there = {e["gid"] for e in returned} | {e["name"] for e in returned}
    things: dict[str, list[Element]] = {}
    for e in given:
        things.setdefault(e.get("tag", "").partition("/")[0], []).append(e)
    out: list[Element] = []
    for code, parts in things.items():
        first, *others = sorted(parts, key=lambda p: p.get("tag", ""))
        apart = any(p["gid"] in there or p["name"] in there for p in others)
        # the bodies of one thing carry its code and «code/02»…: two things of one code are two
        marks = {p.get("tag", "") for p in parts}
        if not others or apart or len(marks) < len(parts) or code not in marks:
            out += parts
        else:
            # measured as one by the reader: where the bodies touch, a face is counted once
            whole = _whole([first, *others], _unparted(first["name"]))
            out.append({**whole, **first.get("joined", {})})
    order = {e["gid"]: i for i, e in reversed(list(enumerate(given)))}
    return sorted(out, key=lambda e: order[e["gid"]])


def _of_house(name: str) -> bool:
    return bool(_base_name(name) or re.match(rf"^({'|'.join(_PIECES)}) \d\d\b", name))


def _split_plot(
    returned: Reading, base: Reading, given: Reading
) -> tuple[Reading, list[Element], list[Element], list[Element]]:
    """A returned file of the whole plot as four: the house; what stood around it as it was
    given out; what stands there now; objects the file was not given out with.

    An object is of the plot by its GlobalId or by its name. What an editor nested in it goes
    with it: people draw inside a group, and the group is still the bench.
    """
    codes = {e["name"] for e in base["elements"]}
    house = {e["gid"] for e in base["elements"] if e.get("gid")}
    around: list[Element] = []
    called: dict[str, str] = {}  # the plain names of the house as they were given out
    for e in given["elements"]:
        code, slash, _ = e.get("tag", "").partition("/")
        if e["gid"] in house or (slash and code in codes and _of_house(e["name"])):
            called[e["gid"]] = e["name"]
        elif "box" in e:
            around.append(_whole([e], e["name"]))
    ids = {e["gid"] for e in around}
    names = {e["name"] for e in around if not _of_house(e["name"])}
    names |= {_unparted(name) for name in names}  # a thing given out in parts, returned whole
    present = {e["name"] for e in returned["elements"]}
    by_step = {e["step"]: e for e in returned["elements"]}

    def known(e: Element) -> bool:
        # a part of the house under a new name keeps its id: a namesake elsewhere is not it
        return e.get("gid") in ids or (e.get("gid") not in called and e["name"] in names)

    def up(e: Element) -> list[Element]:
        line = [e]
        while (whole := by_step.get(line[-1].get("whole", 0))) and len(line) < 50:
            line.append(whole)
        return line

    # where the file keeps the house's own ids, a thing of another building is never a part of
    # the house by its name alone: a new house calls its roof «Кровля» as the old one does
    homes = {
        e.get("place", "").partition(" · ")[0]
        for e in returned["elements"]
        if e.get("gid") in house
    } - {""}

    def elsewhere(e: Element) -> bool:
        building = e.get("place", "").partition(" · ")[0]
        return bool(homes) and bool(building) and building not in homes

    mine: dict[int, list[Element]] = {}
    strange: dict[int, list[Element]] = {}
    rest: list[Element] = []
    for e in returned["elements"]:
        line = up(e)
        top = next((x for x in line if known(x)), None)
        if top is not None:
            if "box" in e:
                mine.setdefault(top["step"], []).append(e)
        elif (
            "box" not in e
            or "area" not in e
            or e["cls"] in DERIVED
            or any(
                x.get("gid") in called or (_of_house(x["name"]) and not elsewhere(e)) for x in line
            )
        ):
            # a part of the house under a new name is still that part: the portal names them
            plain = called.get(e.get("gid", ""))
            renamed = plain and plain not in present and not _of_house(e["name"])
            rest.append({**e, "name": plain} if renamed else e)
        else:
            # SketchUp puts a whole imported model under one object named as its file
            inside = [x for x in line if not x["name"].endswith(".ifc")] or [e]
            strange.setdefault(inside[-1]["step"], []).append(e)
    if not mine:  # a file of the house alone: strange objects are told of as before
        return returned, around, [], []
    stands = [_whole(parts, by_step[step]["name"]) for step, parts in mine.items()]
    new = [_whole(parts, by_step[step]["name"]) for step, parts in strange.items()]
    for step, e in zip([*mine, *strange], [*stands, *new], strict=True):
        e["gid"] = by_step[step]["gid"]
        e["place"] = _place(up(by_step[step]))
    return {**returned, "elements": rest}, around, stands, new


def _place(line: list[Element]) -> str:
    """Building and group of an object: the owner's own group wins over the file's storey."""
    building, _, group = line[-1].get("place", "").partition(" · ")
    for x in line[1:]:
        if x["name"] and x["name"] != UNNAMED and not x["name"].endswith(".ifc"):
            group = _bare(x["name"])
            break
    return f"{building} · {group}" if building and group else group


def _bare(name: str) -> str:
    """A name without what SketchUp adds by itself: the «#1» of a repeated component, the
    «Компонент#1» of a component nobody named, the same words said twice (component and
    instance under one name)."""
    name = _NOBODY_NAMED.sub("", re.sub(r"#\d+$", "", name).strip())
    words = name.split()
    half = len(words) // 2
    return " ".join(words[:half]) if half and words[:half] == words[half:] else name


def plot_names(repo_root: Path) -> dict[str, tuple[str, str]]:
    """The names the portal keeps for objects of the plot: as the file says → (name, group).

    The owner's file keeps its own words, the base the standard ones: a returned file is read
    under the portal's names, so it never asks to rename an object back.
    """
    path = repo_root / PLOT_NAMES
    if not path.is_file():
        return {}
    rows = csv.DictReader(
        io.StringIO(path.read_text(encoding="utf-8").lstrip("\ufeff")), delimiter=";"
    )
    return {
        row["в файле"].strip(): (row["название"].strip(), (row.get("группа") or "").strip())
        for row in rows
        if (row.get("в файле") or "").strip() and (row.get("название") or "").strip()
    }


def _called(reading: Reading, names: dict[str, tuple[str, str]]) -> Reading:
    """A returned file with its objects under the names the portal keeps for them."""
    elements = [
        {**e, "name": names[_bare(e["name"])][0]} if _bare(e.get("name", "")) in names else e
        for e in reading["elements"]
    ]
    return {**reading, "elements": elements}


def _grouped(objects: list[Element], names: dict[str, tuple[str, str]]) -> None:
    """The group the portal keeps for an object stands instead of the file's."""
    groups = {name: group for name, group in names.values() if group}
    for e in objects:
        if e["name"] in groups:
            e["place"] = groups[e["name"]]


def _far(a: Element, b: Element) -> int:
    return sum(abs(x - y) for x, y in zip(a["box"], b["box"], strict=True))


def _stem(name: str) -> str:
    """A name without the number and the part the export adds."""
    return re.sub(r"( \d\d)?(, часть \d+)?$", "", name)


def _paired(
    given: list[Element], returned: list[Element], new: list[Element]
) -> tuple[list[tuple[Element, Element]], list[Element], list[Element], list[Element]]:
    """Each given object with what it is now; the missing; the copies; the unknown.

    By GlobalId first, then by name, then by standing in the same place with the same shape,
    then by the name without its number: a copy a person made last time has a number in the
    base now, and in their own file it still carries the name of its original.
    """
    left = list(given)
    free = list(returned)
    unknown = list(new)
    pairs: list[tuple[Element, Element]] = []

    def take(o: Element, n: Element, pool: list[Element]) -> None:
        pairs.append((o, n))
        left[:] = [e for e in left if e is not o]
        pool[:] = [e for e in pool if e is not n]

    def rounds(key: Callable[[Element], Any]) -> None:
        close = sorted(
            ((_far(o, n), i, k) for i, o in enumerate(left) for k, n in enumerate(free)
             if key(o) == key(n)),
        )  # fmt: skip
        olds, news = list(left), list(free)
        done: set[int] = set()
        gone: set[int] = set()
        for _, i, k in close:  # the nearest first: a copy may carry the id of its original
            if i not in done and k not in gone:
                done.add(i)
                gone.add(k)
                take(olds[i], news[k], free)

    rounds(lambda e: e["gid"])
    rounds(lambda e: e["name"])
    for pool in (free, unknown):
        for o in list(left):
            n = next((e for e in pool if not _edits(o, e)), None)
            if n is not None:
                take(o, n, pool)
    rounds(lambda e: _stem(e["name"]))
    return pairs, left, free, unknown


def _repainted(o: Element, n: Element) -> bool:
    def within(a: list[Any], b: list[Any]) -> bool:
        return all(
            any(max(abs(x - y) for x, y in zip(c, d, strict=True)) <= SAME_COLOUR for d in b)
            for c in a
        )

    return not (within(o["colours"], n["colours"]) and within(n["colours"], o["colours"]))


def _edits(o: Element, n: Element) -> list[str]:
    """What was done to an object, in words; nothing if it stands as it stood."""
    lines = _moved(o["box"], n["box"])
    if not lines:
        reshaped = abs(o["area"] - n["area"]) > max(0.002, o["area"] * 0.001)
        if reshaped or max(abs(a - b) for a, b in zip(o["middle"], n["middle"], strict=True)) > 3:
            lines.append("Форма изменена, габариты прежние.")
    if _repainted(o, n):
        lines.append("Цвет изменён.")
    return lines


def compare_plot(
    given: list[Element], returned: list[Element], new: list[Element]
) -> dict[str, Any]:
    """What was moved, reshaped, painted, copied or taken away around the house, in words.

    A file with none of the plot's objects is a file of the house alone: nothing is said of
    the plot then, instead of calling all of it removed. Every change carries what the site
    model needs to take it over (`scripts/plot_apply_worker.py`).
    """
    if not returned:
        return {"objects": 0, "changes": [], "names": [], "missing": [], "new": []}
    given = _parts_as_one(given, returned)
    pairs, gone, copies, unknown = _paired(given, returned, new)
    # a thing of another building that only shares a name with one of the plot's is not its
    # copy: an object detailed in a file of its own may call its cladding as a neighbour does
    ids = {e["gid"] for e in given}
    homes = {(e["place"].partition(" · ")[0], _stem(e["name"])) for e in given}
    strangers = [
        n
        for n in copies
        if n["gid"] not in ids
        and " · " in n["place"]
        and (n["place"].partition(" · ")[0], _stem(n["name"])) not in homes
    ]
    copies = [n for n in copies if not any(n is e for e in strangers)]
    unknown = [*unknown, *strangers]
    order = {id(e): i for i, e in enumerate(given)}
    changes: list[dict[str, Any]] = []
    for o, n in sorted(pairs, key=lambda p: order[id(p[0])]):
        lines = _edits(o, n)
        if lines:
            edit = {
                "do": "replace",
                "tag": o["tag"],
                "steps": n["steps"],
                "paint": _repainted(o, n),
            }
            changes.append({"name": o["name"], "place": o["place"], "lines": lines, "edit": edit})
    for n in copies:
        same = [e for e in given if e["gid"] == n["gid"]] or [
            e for e in given if _stem(e["name"]) == _stem(n["name"])
        ]
        like = min(same, key=lambda e: abs(e["area"] - n["area"]))
        at = " × ".join(str(round((n["box"][i] + n["box"][i + 3]) / 2)) for i in (0, 1))
        changes.append(
            {
                "name": n["name"],
                "place": like["place"],
                "lines": [f"Новый предмет: копия, середина в точке {at} мм."],
                "edit": {"do": "add", "like": like["tag"], "gid": n["gid"], "steps": n["steps"],
                         "name": _new_name(like, n),
                         # a copy has no group of its own in the base: its original's may be
                         # the owner's, not the import's, so it is written in full
                         "place": _new_place(like, n) or like["place"]},
            }
        )  # fmt: skip
    return {
        "objects": len(pairs) + len(copies),
        "changes": changes,
        "names": _names(pairs, order),
        "groups": dict(Counter(e["place"] for e in given)),
        "missing": [
            {"name": o["name"], "place": o["place"], "edit": {"do": "remove", "tag": o["tag"]}}
            for o in gone
        ],
        "new": [
            {
                "name": n["name"],
                "size": [n["box"][i + 3] - n["box"][i] for i in range(3)],
                "edit": {"do": "add", "like": "", "gid": n["gid"], "steps": n["steps"],
                         "name": _bare(n["name"]), "place": _full(n["place"], YARD)},
            }
            for n in unknown
        ],
    }  # fmt: skip


def _full(place: str, building: str) -> str:
    """A place with its building; a group outside every building goes to the given one."""
    return place if " · " in place or not place else f"{building} · {place}"


def _new_place(o: Element, n: Element) -> str:
    """The group the owner moved an object to; empty if it stays (or the file does not say)."""
    place = _full(n["place"], o["place"].partition(" · ")[0])
    return "" if place == o["place"] else place


def _new_name(o: Element, n: Element) -> str:
    """The name the owner gave; empty if it is the same but for the number of the export."""
    name = _bare(n["name"])
    same = not name or name == UNNAMED or _stem(name) == _stem(o["name"])
    return "" if same or _of_house(name) else name


def _names(pairs: list[tuple[Element, Element]], order: dict[int, int]) -> list[dict[str, Any]]:
    """What the owner called and grouped in their own way."""
    out = []
    for o, n in sorted(pairs, key=lambda p: order[id(p[0])]):
        name, place = _new_name(o, n), _new_place(o, n)
        if name or place:
            edit = {"do": "name", "tag": o["tag"], "name": name, "place": place}
            out.append({"name": o["name"], "place": o["place"], "edit": edit})
    return out


def _names_text(names: list[dict[str, Any]]) -> list[str]:
    """New names one by one, moves between groups counted: a tidied file has hundreds."""
    lines = [f"  {_label(n)} → {n['edit']['name']}" for n in names if n["edit"]["name"]]
    moves = Counter((n["place"], n["edit"]["place"]) for n in names if n["edit"]["place"])
    lines += [f"  группа {was} → {now}: предметов {k}" for (was, now), k in moves.items()]
    return lines


def _missing_text(missing: list[dict[str, Any]], groups: dict[str, int]) -> list[str]:
    """What the file does not have; a group gone whole in one line."""
    gone = Counter(m["place"] for m in missing)
    whole = {place for place, k in gone.items() if k > 1 and k == groups.get(place)}
    lines = [f"  {place}: нет всей группы, предметов {gone[place]}." for place in sorted(whole)]
    lines += [f"  {_label(m)}. В файле нет." for m in missing if m["place"] not in whole]
    return lines


def plot_edits(plot: dict[str, Any], take: list[str], remove: list[str] | None) -> list[Element]:
    """The edits to write: every change; the unknown and the missing only as they were named.

    SketchUp puts its own things into a file (the figure of a person, the texts of the
    dimensions) and leaves out what is hidden, so neither is taken for the owner's wish.
    `remove` empty means everything the file does not have.
    """
    edits = [c["edit"] for c in [*plot["changes"], *plot.get("names", [])]]
    for name in take:
        found = [n["edit"] for n in plot["new"] if n["name"] == name]
        if not found:
            raise BaseReturnError(f"Нового предмета «{name}» в файле нет.")
        edits += found
    if remove is not None:
        for name in remove:
            if not any(name in (m["name"], _label(m)) for m in plot["missing"]):
                raise BaseReturnError(f"«{name}» в файле есть или такого предмета нет.")
        edits += [
            m["edit"]
            for m in plot["missing"]
            if not remove or m["name"] in remove or _label(m) in remove
        ]
    return edits


def _label(thing: dict[str, Any]) -> str:
    return f"{thing['place']}: {thing['name']}"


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


def is_current(repo_root: Path, record: dict[str, Any]) -> bool:
    """Whether the difference is still against the base as it stands."""
    base = repo_root / BASE
    if not base.is_file():
        return False
    # a return kept before the plot was compared says nothing of the site model
    return bool(
        record["base_sha256"] == hashlib.sha256(base.read_bytes()).hexdigest()
        and record.get("site_sha256") in (None, _site_hash(repo_root))
    )


def _site_hash(repo_root: Path) -> str:
    site = repo_root / base_export.SITE
    return hashlib.sha256(site.read_bytes()).hexdigest() if site.is_file() else ""


def check(repo_root: Path, cad_python: Path, ifc: Path) -> dict[str, Any]:
    """A returned file against the base as it stands now; nothing is stored."""
    base = repo_root / BASE
    if not base.is_file():
        raise BaseReturnError("Основы дома на сервере нет: сравнить не с чем.")
    try:
        plan: dict[str, Any] | None = base_plan.load(repo_root)
    except base_plan.BasePlanError:
        plan = None
    if plan is not None and plan.get("from_file"):
        return _check_file(repo_root, cad_python, ifc, plan)
    tbl = table(repo_root)
    plot = repo_root / base_export.PLOT
    files = [base, ifc, *([plot] if plot.is_file() else [])]
    with ThreadPoolExecutor(len(files)) as pool:
        house, returned, *given = pool.map(lambda path: read(path, cad_python), files)
    stood: list[Element] = []
    stands: list[Element] = []
    new: list[Element] = []
    if given:
        names = plot_names(repo_root)
        returned, stood, stands, new = _split_plot(_called(returned, names), house, given[0])
        _grouped([*stands, *new], names)
    difference = compare(house, returned, tbl, plan)
    difference["plot"] = compare_plot(stood, stands, new)
    rows = [row for change in difference["changes"] for row in change["table"]]
    try:
        difference["rooms"], difference["table_note"] = rooms_after(repo_root, cad_python, rows)
    except BaseReturnError as exc:
        difference["rooms"], difference["table_note"] = [], str(exc)
    difference["base_sha256"] = hashlib.sha256(base.read_bytes()).hexdigest()
    difference["site_sha256"] = _site_hash(repo_root)
    return difference


def _check_file(
    repo_root: Path, cad_python: Path, ifc: Path, plan: dict[str, Any]
) -> dict[str, Any]:
    """A new file of a house that came as its author's file, against the plan as it stands.

    Such a house has no table of sizes: the file itself is the base. The difference says
    what became of the rooms and which points of the sections the new walls leave off; on the
    word of the one who leads the object the file takes the place of the one before.
    """
    from karkas_ai.services import object_plan, object_takeoff, plot_objects, sections
    from karkas_ai.services import section_files as files

    base = repo_root / BASE
    checks: list[dict[str, Any]] = []
    new: dict[str, Any] | None = None
    try:
        data = object_takeoff.measure(repo_root, ifc, cad_python)
    except object_takeoff.TakeoffError as exc:
        checks.append({"ok": False, "text": f"Файл не читается: {exc}"})
    else:
        checks.append({"ok": True, "text": "Файл читается."})
        new = object_plan.of(data, str(plan.get("name") or ""), repo_root)
        if new is None:
            checks.append({"ok": False, "text": object_plan.why_not(data)})
        else:
            checks.append({"ok": True, "text": f"Помещений в файле: {len(new['rooms'])}."})
    lines = plot_objects._room_lines(new, plan) if new is not None else []
    off: list[str] = []
    if new is not None:
        for section in sections.points():
            path = repo_root / section.table
            if path.is_file():
                rows = files.parse_csv(path.read_text(encoding="utf-8"))
                off += [f"{section.name}: {x}" for x in files.reseat(rows, plan, new)[1]]
    return {
        "house_file": True,
        "differs": hashlib.sha256(ifc.read_bytes()).hexdigest()
        != hashlib.sha256(base.read_bytes()).hexdigest(),
        "checks": checks,
        "changes": [
            {
                "name": "",
                "title": line.rstrip("."),
                "lines": [],
                "needs": [],
                "table": [],
                "new_opening": [],
            }
            for line in lines
        ],
        "points_off": off,
        "missing": [],
        "outside": [],
        "plot": None,
        "derived_absent": {"openings": 0, "spaces": 0},
        "rooms": [],
        "table_note": "",
        "base_sha256": hashlib.sha256(base.read_bytes()).hexdigest(),
        "site_sha256": _site_hash(repo_root),
    }


def _apply_file(
    repo_root: Path, cad_python: Path, record: dict[str, Any], by: str, status_base_url: str
) -> dict[str, Any]:
    """The returned file becomes the house; the plan, the points and the files follow it."""
    from karkas_ai.services import object_setup, package_bom
    from karkas_ai.services.rebuild_tx import run_rebuild_transaction

    number = int(record["number"])
    if not record.get("differs"):
        raise BaseReturnError("Вносить нечего: это тот же файл, что уже стоит основой.")
    if any(not c["ok"] for c in record["checks"]):
        raise BaseReturnError("Файл не прошёл приём: исправьте выгрузку и верните её снова.")
    name = str(base_plan.load(repo_root).get("name") or "")

    def write() -> dict[str, Any]:
        try:
            done = object_setup.base(repo_root, file_of(repo_root, number), cad_python, name)
        except object_setup.SetupError as exc:
            raise BaseReturnError(str(exc)) from exc
        object_setup.files(repo_root)
        # the sheets follow the new walls: so do the packages made from the tables
        done["packages"] = package_bom.rebuild(repo_root, status_base_url)
        return done

    done = run_rebuild_transaction(repo_root, write)
    record["applied"] = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "by": by,
        "rows": [],
        "plot_edits": 0,
        "base_sha256": hashlib.sha256((repo_root / BASE).read_bytes()).hexdigest(),
    }
    _store(repo_root, record)
    return {"packages_rebuilt": done["packages"], "points_off": done["moved"]}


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
    take: list[str] | None = None,
    remove: list[str] | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Write a returned file's edits into the base and rebuild what they touch.

    The house goes through its table of sizes, everything around it straight into the site
    model. Unknown objects come in by name (`take`), missing ones go by name (`remove`, an
    empty list for all of them). Without a change of the house its packages stay as issued.

    The base model is locked: call this only on the word of the one who leads the object.
    The edit and the rebuild are one transaction, a failed rebuild leaves the table as it was.
    """
    record = load(repo_root, number)
    if record.get("applied"):
        raise BaseReturnError(f"Возврат {number} уже внесён в основу.")
    base = repo_root / BASE
    if not is_current(repo_root, record):
        raise BaseReturnError(
            "Основа с тех пор изменилась: сравните файл с ней заново, прежде чем вносить."
        )
    if record.get("house_file"):
        return _apply_file(
            repo_root, resolve_freecad_python(freecad_cmd), record, by, status_base_url
        )
    plot = record.get("plot") or {"changes": [], "missing": [], "new": []}
    edits = plot_edits(plot, take or [], remove)
    rows = [r for change in record["changes"] for r in change["table"]]
    if with_new_openings:
        rows += [r for change in record["changes"] for r in change.get("new_opening", [])]
    if not rows and not edits:
        raise BaseReturnError("Вносить нечего: файл ничего не меняет.")
    day = str(record["at"])[:10]
    source = f"Владелец, правка в SketchUp: возврат {number}, {record['file']}, {day}"

    def write() -> None:
        if rows:
            _rewrite(repo_root / TABLE, rows, source)
        if edits:
            write_plot(
                repo_root, resolve_freecad_python(freecad_cmd), file_of(repo_root, number), edits
            )

    if rows:
        result = refresh_eh_derived_artifacts(
            repo_root=repo_root,
            freecad_cmd=freecad_cmd,
            blender_cmd=blender_cmd,
            status_base_url=status_base_url,
            progress_cb=progress_cb,
            before_rebuild=write,
            bump_versions=True,
        )
    else:
        result = refresh_plot_artifacts(
            repo_root, freecad_cmd, blender_cmd, before_rebuild=write, progress_cb=progress_cb
        )
    record["applied"] = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "by": by,
        "rows": rows,
        "plot_edits": len(edits),
        "base_sha256": hashlib.sha256(base.read_bytes()).hexdigest(),
    }
    _store(repo_root, record)
    return result


def dismiss(repo_root: Path, number: int, by: str) -> dict[str, Any]:
    """The one who leads the object decided not to write it in; the file stays kept."""
    record = load(repo_root, number)
    if record.get("applied"):
        raise BaseReturnError(f"Возврат {number} уже внесён в основу.")
    record["dismissed"] = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "by": by}
    _store(repo_root, record)
    return record


def write_plot(repo_root: Path, cad_python: Path, returned: Path, edits: list[Element]) -> None:
    """The edits into the site model; the model as it was goes to the archive."""
    site = repo_root / base_export.SITE
    with tempfile.TemporaryDirectory() as tmp:
        todo, out = Path(tmp) / "edits.json", Path(tmp) / "site.ifc"
        todo.write_text(json.dumps(edits, ensure_ascii=False), encoding="utf-8")
        try:
            subprocess.run(  # noqa: S603 — our own worker, fixed arguments
                [
                    str(cad_python),
                    str(PLOT_WORKER),
                    str(site),
                    str(returned),
                    str(todo),
                    str(out),
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=300,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            detail = getattr(exc, "stderr", "") or str(exc)
            raise BaseReturnError(
                f"Правки участка не внеслись, модель прежняя: {detail.strip()[-300:]}"
            ) from exc
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        kept = repo_root / "99_ARCHIVE/01_BASE_GEOMETRY" / f"{stamp}_plot_edit"
        kept.mkdir(parents=True)
        shutil.copy2(site, kept / site.name)
        shutil.copyfile(out, site)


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


def sections(difference: dict[str, Any]) -> list[dict[str, Any]]:
    """The difference by its parts, each a title and its lines, for a screen."""
    out: list[dict[str, Any]] = []

    def part(key: str, title: str, lines: list[str]) -> None:
        if lines:
            out.append({"key": key, "title": title, "lines": [line.strip() for line in lines]})

    part("failed", "Файл не прошёл приём", [c["text"] for c in difference["checks"] if not c["ok"]])
    lines = []
    for change in difference["changes"]:
        lines.append(" ".join([change["title"] + ".", *change["lines"]]))
        lines += [f"Нужно: {need}" for need in change["needs"]]
    part("changed", "Дом: было → стало", lines)
    if difference.get("house_file") and difference.get("differs") and not lines:
        part(
            "same_rooms", "Дом: было → стало", ["Помещения те же: размеры в чистоте не изменились."]
        )
    part("points", "Точки разделов после правки", list(difference.get("points_off") or []))
    part(
        "rooms",
        "Помещения в чистоте после правки",
        [
            f"{r['number']}. {r['name']}: {r['was']['x']} × {r['was']['y']} мм, "
            f"{r['was']['area_m2']} м² → {r['now']['x']} × {r['now']['y']} мм, "
            f"{r['now']['area_m2']} м²"
            for r in difference.get("rooms", [])
        ],
    )
    part(
        "windows",
        "Новые окна в свободных отверстиях",
        [
            f"{change['title']}: {r['field']} {r['now']}"
            for change in difference["changes"]
            for r in change.get("new_opening", [])
        ],
    )
    part(
        "note",
        "Таблица размеров",
        [difference["table_note"]] if difference.get("table_note") else [],
    )
    part(
        "house_missing",
        "В файле нет частей дома",
        [
            m["name"] if said(m["name"]) == m["name"] else said(m["name"])
            for m in difference["missing"]
        ],
    )
    plot = difference.get("plot") or {}
    part(
        "plot",
        "Участок: было → стало",
        [f"{_label(c)}. {' '.join(c['lines'])}" for c in plot.get("changes", [])],
    )
    part("names", "Новые названия и группы", _names_text(plot.get("names", [])))
    part(
        "missing",
        "Чего в файле нет: убрано или скрыто",
        _missing_text(plot.get("missing", []), plot.get("groups", {})),
    )
    seen = Counter(n["name"] for n in plot.get("new", []))
    part("new", "Незнакомые предметы", [f"{name} × {count}" for name, count in seen.items()])
    part(
        "outside",
        "Не из основы, в сравнение не входят",
        [f"{o['name']} × {o['count']}" for o in difference["outside"]],
    )
    return out


def choices(difference: dict[str, Any]) -> dict[str, Any]:
    """What the one who leads the object may add to the edit: each only on their word."""
    plot = difference.get("plot") or {}
    return {
        "windows": any(change.get("new_opening") for change in difference["changes"]),
        "new": list(dict.fromkeys(n["name"] for n in plot.get("new", []))),
        "missing": len(plot.get("missing", [])),
    }


def writes_anything(difference: dict[str, Any]) -> bool:
    """Whether the file changes the base without anything added by choice."""
    plot = difference.get("plot") or {}
    rows = any(change["table"] for change in difference["changes"])
    if difference.get("house_file"):  # the file itself is the base: any other file changes it
        return bool(difference.get("differs"))
    return bool(rows or plot.get("changes") or plot.get("names"))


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
        lines += [f"  {_label(c)}. {' '.join(c['lines'])}" for c in plot["changes"]]
        if not plot["changes"] and not plot["missing"] and not plot.get("names"):
            lines.append("  Отличий нет.")
        if plot.get("names"):
            lines += ["", "Новые названия и группы:", *_names_text(plot["names"])]
        if plot["missing"]:
            lines += ["", "Чего в файле нет (убрано или скрыто):"]
            lines += _missing_text(plot["missing"], plot.get("groups", {}))
        if plot["new"]:
            lines += ["", "Незнакомые предметы, вносятся только по названию:"]
            seen = Counter(n["name"] for n in plot["new"])
            lines += [f"  {name} × {count}" for name, count in seen.items()]
    if difference["outside"]:
        lines += ["", "Объекты не из основы, в сравнение не входят:"]
        lines += [f"  {o['name']} × {o['count']}" for o in difference["outside"]]
    return "\n".join(lines)
