"""A section comes back from the specialist: the table of points, the drawing, or both.

The specialist takes `ЭО_точки.xlsx` and `ЭО_план.dxf`, works in their own programs and returns
them. The change is what differs from the version they took (its mark stands in the table), and
it is laid over the table as it is now, so work done meanwhile is not lost. The place of a point
is taken from the table when it changed there, else from the drawing. Receiving changes nothing;
applying writes the table and rebuilds the sheets and the package, on the word of the one who
leads the object. A point the drawing lacks is only named: a hidden layer is not exported either.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import shutil
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ezdxf import recover
from ezdxf.lldxf.const import DXFError
from openpyxl import load_workbook

from karkas_ai.services import (
    base_plan,
    clashes,
    object_plan,
    object_purchase,
    section_cost,
    section_files,
)
from karkas_ai.services.section_files import CEILING, FLAT, FLOOR, OUTSIDE, Row, SectionFileError
from karkas_ai.services.sections import ELECTRICS, TABLES, RoomTable, Section, by_key
from karkas_ai.services.sections import objects as sections_over

TABLE = ELECTRICS.table
RETURNS = Path("02_WORK_IN_PROGRESS/section_returns")
ISSUED = RETURNS / "issued"
OUT = Path("02_WORK_IN_PROGRESS/package_standard")
PLAN_FILE = "План_дома.dxf"
MOVED_MM = 5  # a smaller step is the rounding of a program, not somebody's edit
AT_WALL_MM = 300  # farther from every wall than this: the point is not on a wall
_MARK = "Сделано на основе версии: "
_NAMED = re.compile(r"_([0-9a-f]{8})\.csv$")
_WORDS = {
    "room": "помещение", "key": "прибор", "place": "где", "along": "вдоль", "across": "от севера",
    "height": "высота", "line": "линия", "control": "клавиша", "length": "длина", "turn": "поворот",
    "note": "примечание",
}  # fmt: skip
_PLACE = ("room", "place", "along", "across", "x", "y")


def _mark(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:8]


def _read(path: Path) -> list[Row]:
    return section_files.parse_csv(path.read_text(encoding="utf-8"))


def issue_plan(repo_root: Path) -> Path:
    """The plan of the house as a drawing of its own: what a part without files starts over."""
    out = repo_root / OUT
    out.mkdir(parents=True, exist_ok=True)
    section_files.plan_dxf(base_plan.load(repo_root)).saveas(out / PLAN_FILE)
    return out / PLAN_FILE


def plan_of(repo_root: Path, section: Section) -> dict[str, Any]:
    """The plan the section lies over: the house's, or its object's."""
    if section.object:
        return object_plan.load(repo_root, section.object)
    return base_plan.load(repo_root)


def out_of(repo_root: Path, section: Section | RoomTable) -> Path:
    """Where the section's files are given out: an object's lie in the object's folder."""
    own = getattr(section, "object", "")
    return repo_root / OUT / object_plan.slug(own) if own else repo_root / OUT


def taken(repo_root: Path, section: Section, text: str) -> str:
    """Keep this text of the table as a version somebody took, and give its mark: what was
    made from it is later compared with this version, not with the table of that day."""
    kept = repo_root / ISSUED
    kept.mkdir(parents=True, exist_ok=True)
    mark = _mark(text)
    if not (kept / f"{mark}.csv").is_file():
        (kept / f"{mark}.csv").write_text(text, encoding="utf-8")
        house = json.dumps(plan_of(repo_root, section).get("sources") or {}, sort_keys=True)
        (kept / f"{mark}.base.json").write_text(house, encoding="utf-8")
    return mark


def issue(repo_root: Path, section: Section = ELECTRICS) -> list[Row]:
    """The section's files for the specialist, made from the table as it is now."""
    text = (repo_root / section.table).read_text(encoding="utf-8")
    rows, plan = section_files.parse_csv(text), plan_of(repo_root, section)
    out, kept = out_of(repo_root, section), repo_root / ISSUED
    out.mkdir(parents=True, exist_ok=True)
    kept.mkdir(parents=True, exist_ok=True)
    (kept / f"{_mark(text)}.csv").write_text(text, encoding="utf-8")
    # the house the files were made over: a return made over an earlier one is told so
    house = json.dumps(plan.get("sources") or {}, sort_keys=True)
    (kept / f"{_mark(text)}.base.json").write_text(house, encoding="utf-8")
    catalog, standard = section.catalog(), section.standard
    section_files.section_dxf(plan, rows, catalog, standard).saveas(out / section.file("план.dxf"))
    (out / section.file("точки.xlsx")).write_bytes(
        section_files.points_xlsx(rows, catalog, section.lines(), _mark(text), standard)
    )
    (out / section.file("точки.csv")).write_text(text, encoding="utf-8")
    (out / section.file("листы.pdf")).write_bytes(section.sheets(plan, rows))
    if section.object:  # what the object's sections take is listed anew with them
        object_purchase.write(repo_root, section.object)
    for table in TABLES:  # what is drawn from this section's points is drawn anew
        if section.key in table.follows and (repo_root / table.table).is_file():
            table.issue(repo_root)
    return rows


def follow(repo_root: Path, name: str, before: dict[str, Any] | None) -> list[str]:
    """The sections of an object after its new file: the points follow their walls and the
    files are made anew. Returns what a person should look at."""
    off: list[str] = []
    for section in sections_over(repo_root, name):
        path = repo_root / section.table
        try:
            plan = plan_of(repo_root, section)
            if before is not None:
                rows, away = section_files.reseat(_read(path), before, plan)
                path.write_text(section_files.rows_csv(rows), encoding="utf-8")
                off += [f"{section.name}: {x}" for x in away]
            issue(repo_root, section)
        except (ValueError, KeyError) as exc:  # a room the new file no longer has
            off.append(f"{section.name}: файлы раздела не пересобраны — {exc}")
    return off


# --- reading what came back


def read_table(name: str, data: bytes, section: Section = ELECTRICS) -> tuple[list[Row], str]:
    """The returned table and the mark of the version it was made from (empty: not said)."""
    if name.lower().endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1251", errors="replace")
        return section_files.parse_csv(text, new_points=True), ""
    try:
        book = load_workbook(io.BytesIO(data), data_only=True)
    except Exception as exc:  # openpyxl raises whatever the broken archive makes it raise
        raise SectionFileError(f"Таблица «{name}» не читается.") from exc
    if "Точки" not in book.sheetnames:
        raise SectionFileError("В таблице нет листа «Точки».")
    mark = ""
    if "Как заполнять" in book.sheetnames:
        for (cell,) in book["Как заполнять"].iter_rows(max_col=1, values_only=True):
            if str(cell or "").startswith(_MARK):
                mark = str(cell)[len(_MARK) :].strip(" .")
    keys = {str(v.get("name", k)): k for k, v in section.catalog().items() if v.get("kind")}
    lines = {name: key for key, name in section.lines().items()}
    out = io.StringIO()
    rows = csv.writer(out, delimiter=";")
    rows.writerow([column for column, _ in section_files.COLUMNS])
    for cells in book["Точки"].iter_rows(
        min_row=2, max_col=len(section_files.COLUMNS), values_only=True
    ):
        words = [str(c).strip() if c is not None else "" for c in cells]
        if any(words):
            words[2], words[7] = keys.get(words[2], words[2]), lines.get(words[7], words[7])
            rows.writerow(words)
    return section_files.parse_csv(out.getvalue(), new_points=True), mark


def read_drawing(path: Path, section: Section = ELECTRICS) -> section_files.Drawn:
    try:
        doc, _ = recover.readfile(path)
    except (OSError, DXFError) as exc:
        raise SectionFileError(f"Чертёж «{path.name}» не читается: нужен DXF.") from exc
    drawn = section_files.read_dxf(doc, section.standard)
    if not drawn.points and not drawn.repeated:
        raise SectionFileError(
            f"На чертеже нет ни одной точки с номером (блоки «{section.standard.code}_…»)."
        )
    return drawn


# --- the place of a point


def _rects(plan: dict[str, Any]) -> dict[str, tuple[float, float, float, float]]:
    out = {str(r["name"]): tuple(map(float, r["rect"])) for r in plan["rooms"]}
    walls = [w["rect"] for w in plan["walls"]]
    out[OUTSIDE] = (
        min(w[0] for w in walls), min(w[1] for w in walls),
        max(w[2] for w in walls), max(w[3] for w in walls),
    )  # fmt: skip
    return out  # type: ignore[return-value]


def seat(plan: dict[str, Any], row: Row) -> Row:
    """The row with x, y of the place its room, wall and distances name."""
    rects = _rects(plan)
    if row.room not in rects:
        raise SectionFileError(f"нет помещения «{row.room}»")
    x0, y0, x1, y1 = rects[row.room]
    x, y = {
        "север": (x0 + row.along, y1), "юг": (x0 + row.along, y0),
        "запад": (x0, y1 - row.along), "восток": (x1, y1 - row.along),
        CEILING: (x0 + row.along, y1 - row.across),
        FLOOR: (x0 + row.along, y1 - row.across),
    }[row.place]  # fmt: skip
    return replace(row, x=round(x), y=round(y))


def locate(plan: dict[str, Any], row: Row, x: float, y: float) -> Row:
    """The row moved to a place on the drawing: the room and the wall nearest to it."""
    rects = _rects(plan)
    if row.place in FLAT:
        for name, (x0, y0, x1, y1) in rects.items():
            if name != OUTSIDE and x0 <= x <= x1 and y0 <= y <= y1:
                return seat(
                    plan, replace(row, room=name, along=round(x - x0), across=round(y1 - y))
                )
        raise SectionFileError("на чертеже стоит вне помещений")
    best: tuple[float, bool, Row] | None = None
    for name, (x0, y0, x1, y1) in rects.items():
        for side, off, along, span in (
            ("север", abs(y - y1), x - x0, x1 - x0),
            ("юг", abs(y - y0), x - x0, x1 - x0),
            ("запад", abs(x - x0), y1 - y, y1 - y0),
            ("восток", abs(x - x1), y1 - y, y1 - y0),
        ):
            if off > AT_WALL_MM or not 0 <= along <= span:
                continue
            other = (name, side) != (row.room, row.place)
            found = replace(row, room=name, place=side, along=round(along), across=0)
            if best is None or (off, other) < best[:2]:
                best = (off, other, found)
    if best is None:
        raise SectionFileError("на чертеже стоит не у стены")
    return seat(plan, best[2])


# --- the difference


def _name_of(row: Row, section: Section) -> str:
    return f"№ {row.number} {section.catalog().get(row.key, {}).get('name', row.key)}, {row.room}"


def _shown_as(field: str, value: object, section: Section) -> str:
    if field == "key":
        return str(section.catalog().get(str(value), {}).get("name", value))
    if field == "line":
        return section.lines().get(str(value), str(value))
    return str(value) if value != "" else "пусто"


def _changed(was: Row, now: Row) -> dict[str, Any]:
    """Fields a person changed. The place is one thing: the ties, or else x and y."""
    fields = {f: getattr(now, f) for f in _WORDS if getattr(now, f) != getattr(was, f)}
    if not any(f in fields for f in _PLACE) and (
        abs(now.x - was.x) > MOVED_MM or abs(now.y - was.y) > MOVED_MM
    ):
        fields |= {"x": now.x, "y": now.y}
    return fields


def _faults_of(plan: dict[str, Any], row: Row, section: Section) -> list[str]:
    out = []
    if row.key not in section.catalog():
        out.append(f"нет прибора «{row.key}» в каталоге")
    if row.line and row.line not in section.lines():
        out.append(f"нет линии «{row.line}»")
    rects = _rects(plan)
    if row.room not in rects:
        return [*out, f"нет помещения «{row.room}»"]
    x0, y0, x1, y1 = rects[row.room]
    if not (x0 <= row.x <= x1 and y0 <= row.y <= y1):
        out.append("выходит за край помещения")
    elif row.place not in FLAT:
        opening = section_files.opening_at(plan, row)
        if opening:
            out.append(f"попадает в проём {opening}")
    return out


def compare(
    plan: dict[str, Any],
    now: list[Row],
    base: list[Row],
    table: list[Row] | None,
    drawn: section_files.Drawn | None,
    remove: bool = False,
    section: Section = ELECTRICS,
) -> tuple[list[Row], dict[str, list[str]]]:
    """The table as it becomes and the difference in words.

    `base` is the version the specialist took, `now` the table as it stands. What cannot be
    taken is in `refused` (the row stays as it is), what a person should look at in `look`.
    """

    def _name(row: Row) -> str:
        return _name_of(row, section)

    def _shown(field: str, value: object) -> str:
        return _shown_as(field, value, section)

    def _faults(plan: dict[str, Any], row: Row) -> list[str]:
        return _faults_of(plan, row, section)

    current, taken = {r.number: r for r in now}, {r.number: r for r in base}
    says: dict[str, list[str]] = {k: [] for k in ("changed", "new", "removed", "refused", "look")}
    wanted: dict[int, dict[str, Any]] = {}
    fresh: list[Row] = []
    gone: set[int] = set()
    if table is not None:
        for row in table:
            if row.number in taken:
                fields = _changed(taken[row.number], row)
                if fields:
                    wanted[row.number] = fields
            elif row.number:
                says["refused"].append(
                    f"{_name(row)}: такого номера в таблице нет. Новую точку оставьте без номера"
                )
            else:
                fresh.append(row)
        gone = set(taken) - {r.number for r in table}
    if drawn is not None:
        for number, (x, y) in sorted(drawn.points.items()):
            if number not in taken:
                says["refused"].append(f"№ {number}: на чертеже есть, в таблице такого номера нет")
                continue
            was = taken[number]
            if abs(x - was.x) <= MOVED_MM and abs(y - was.y) <= MOVED_MM:
                continue
            if any(f in wanted.get(number, {}) for f in _PLACE):
                says["look"].append(f"№ {number}: место изменено и в таблице, и на чертеже; взято")
                says["look"][-1] += " из таблицы"
                continue
            wanted.setdefault(number, {}).update(x=x, y=y)
        for number, places in sorted(drawn.repeated.items()):
            says["refused"].append(
                f"№ {number}: на чертеже стоит {len(places)} раза. Копии нужен свой номер: "
                "добавьте строку в таблицу"
            )
        for sign, x, y in drawn.added:
            says["refused"].append(
                f"Знак «{sign}» без номера в точке x {x}, y {y}: добавьте строку в таблицу"
            )
        lost = set(taken) - set(drawn.points) - set(drawn.repeated) - gone
        if remove:
            gone |= lost
        else:
            says["look"] += [
                f"{_name(current[n])}: нет на чертеже. Точка остаётся, пока её не уберут явно"
                for n in sorted(lost)
                if n in current
            ]
    out = dict(current)
    for number in sorted(gone & set(current)):
        says["removed"].append(_name(out.pop(number)))
    for number, fields in sorted(wanted.items()):
        if number not in current:
            says["refused"].append(f"№ {number}: точку уже убрали из таблицы")
            continue
        was = current[number]
        try:
            row = replace(was, **{f: v for f, v in fields.items() if f not in ("x", "y")})
            row = locate(plan, row, fields["x"], fields["y"]) if "x" in fields else seat(plan, row)
        except SectionFileError as exc:
            says["refused"].append(f"{_name(was)}: {exc}")
            continue
        # An old fault is not the specialist's: only what the change itself brings refuses it.
        faults = [f for f in _faults(plan, row) if f not in _faults(plan, was)]
        if faults:
            says["refused"].append(f"{_name(was)}: {'; '.join(faults)}")
            continue
        words = [
            f"{word} {_shown(f, getattr(was, f))} → {_shown(f, getattr(row, f))}"
            for f, word in _WORDS.items()
            if getattr(was, f) != getattr(row, f)
        ]
        if not words:
            continue
        crossed = [
            _WORDS[f]
            for f in fields
            if f in _WORDS and getattr(taken[number], f) != getattr(was, f)
        ]
        if crossed:
            says["look"].append(
                f"{_name(was)}: пока файл был у специалиста, здесь уже меняли: {', '.join(crossed)}"
            )
        out[number] = row
        says["changed"].append(f"{_name(was)}: {', '.join(words)}")
    number = max([*taken, *current], default=0)
    for row in fresh:
        title = f"{_shown('key', row.key)}, {row.room}, {row.place}"
        try:
            placed = seat(plan, row) if row.along else locate(plan, row, row.x, row.y)
        except SectionFileError as exc:
            says["refused"].append(f"Новая точка {title}: {exc}")
            continue
        faults = _faults(plan, placed)
        if faults:
            says["refused"].append(f"Новая точка {title}: {'; '.join(faults)}")
            continue
        number += 1
        out[number] = replace(placed, number=number)
        where = f"{placed.place}, вдоль {placed.along}, высота {placed.height}"
        says["new"].append(f"{_name(out[number])}: {where}")
    return [out[n] for n in sorted(out)], says


def _compare_files(
    repo_root: Path, files: list[Path], remove: bool, section: Section | RoomTable = ELECTRICS
) -> tuple[str, dict[str, Any]]:
    """The table's text to write and what the returned files change."""
    if isinstance(section, RoomTable):
        text, says = section.compare(repo_root, files)
        return text, {
            **says,
            "clashes": clashes.added(repo_root, section.table, text),
            "cleared": clashes.cleared(repo_root, section.table, text),
        }
    plan, now = plan_of(repo_root, section), _read(repo_root / section.table)
    table, drawn, mark = None, None, ""
    for path in files:
        kind = path.suffix.lower()
        if kind in {".xlsx", ".csv"} and table is None:
            table, mark = read_table(path.name, path.read_bytes(), section)
        elif kind == ".dxf" and drawn is None:
            drawn = read_drawing(path, section)
        else:
            raise SectionFileError(f"«{path.name}»: нужны одна таблица (XLSX, CSV) и один DXF.")
    if table is None and drawn is None:
        raise SectionFileError("Нужна таблица точек (XLSX, CSV) или чертёж (DXF).")
    if not mark:  # a table whose name ends with the mark of the version it was made from
        named = [_NAMED.search(p.name) for p in files if p.suffix.lower() == ".csv"]
        mark = next((m.group(1) for m in named if m), "")
    taken = repo_root / ISSUED / f"{mark}.csv"
    known = bool(mark) and mark.isalnum() and taken.is_file()
    rows, says = compare(plan, now, _read(taken) if known else now, table, drawn, remove, section)
    if mark and not known:
        says["look"].insert(0, "Версия, с которой сделана таблица, не найдена: сравнено с нынешней")
    house = taken.with_suffix(".base.json")
    made_over = json.loads(house.read_text(encoding="utf-8")) if known and house.is_file() else None
    if made_over is not None and made_over != (plan.get("sources") or {}):
        what = "Объект" if section.object else "Дом"
        note = f"{what} изменился после того, как файл был взят: точки сверены с нынешними стенами"
        says["look"].insert(0, note)
    says["effect"] = section.effect(plan, now, rows) if rows != now else []
    says["money"] = (
        section_cost.difference(repo_root, section, plan, now, rows) if rows != now else []
    )
    text = section_files.rows_csv(rows)
    met, over = rows != now, section.object  # an object's sections meet over its own plan
    says["clashes"] = clashes.added(repo_root, section.table, text, over) if met else []
    says["cleared"] = clashes.cleared(repo_root, section.table, text, over) if met else []
    return text, {"points": len(rows), **says}


# --- keeping and applying


def _folder(repo_root: Path, number: int) -> Path:
    folder = repo_root / RETURNS / str(number)
    if not (folder / "record.json").is_file():
        raise SectionFileError(f"Возврата {number} нет.")
    return folder


def _save(folder: Path, record: dict[str, Any]) -> None:
    text = json.dumps(record, ensure_ascii=False, indent=1)
    (folder / "record.json").write_text(text, encoding="utf-8")


def receive(
    repo_root: Path, files: list[Path], by: str, section: Section | RoomTable = ELECTRICS
) -> dict[str, Any]:
    """Keep what came back with its difference; the table is not touched."""
    _, says = _compare_files(
        repo_root, files, remove=False, section=section
    )  # a file that cannot be read stops here
    root = repo_root / RETURNS
    root.mkdir(parents=True, exist_ok=True)
    number = max((int(p.name) for p in root.iterdir() if p.name.isdigit()), default=0) + 1
    folder = root / str(number)
    folder.mkdir()
    for path in files:
        shutil.copyfile(path, folder / path.name)
    record = {
        "number": number, "section": section.key, "by": by,
        "at": datetime.now(UTC).isoformat(),
        "files": [p.name for p in files], "difference": says, "applied": None,
    }  # fmt: skip
    _save(folder, record)
    return record


def load(repo_root: Path, number: int) -> dict[str, Any]:
    record: dict[str, Any] = json.loads(
        (_folder(repo_root, number) / "record.json").read_text(encoding="utf-8")
    )
    record.setdefault("section", ELECTRICS.key)  # kept before the second section came
    return record


def listing(repo_root: Path, section: Section | RoomTable | None = None) -> list[dict[str, Any]]:
    """What came back, the latest first; of one section when it is named."""
    root = repo_root / RETURNS
    numbers = (
        sorted((int(p.name) for p in root.iterdir() if p.name.isdigit()), reverse=True)
        if root.is_dir()
        else []
    )
    out = []
    for number in numbers:
        try:
            record = load(repo_root, number)
        except (SectionFileError, ValueError):
            continue
        if section is None or record["section"] == section.key:
            out.append(record)
    return out


def file_of(repo_root: Path, number: int, name: str) -> Path:
    record = load(repo_root, number)
    if name not in record["files"]:
        raise SectionFileError("Такого файла в возврате нет.")
    return _folder(repo_root, number) / name


def dismiss(repo_root: Path, number: int, by: str) -> dict[str, Any]:
    """The one who leads the object decided not to write it in; the files stay kept."""
    record = load(repo_root, number)
    if record["applied"]:
        raise SectionFileError(f"Возврат {number} уже внесён: {record['applied']['at']}.")
    record["dismissed"] = {"by": by, "at": datetime.now(UTC).isoformat()}
    _save(_folder(repo_root, number), record)
    return record


def apply(
    repo_root: Path,
    number: int,
    by: str,
    rebuild: Callable[[Callable[[], object]], dict[str, Any]],
    remove: bool = False,
) -> dict[str, Any]:
    """Write the change into the table and rebuild; a failed rebuild leaves all as it was.

    `rebuild` runs its argument inside its transaction, before it builds the package.
    """
    folder = _folder(repo_root, number)
    record = load(repo_root, number)
    section = by_key(record["section"], repo_root)
    if record["applied"]:
        raise SectionFileError(f"Возврат {number} уже внесён: {record['applied']['at']}.")

    def write() -> None:
        # compared anew inside the transaction: the table may have changed since it was received
        text, says = _compare_files(
            repo_root, [folder / n for n in record["files"]], remove, section
        )
        if not (says["changed"] or says["new"] or says["removed"]):
            raise SectionFileError("В возвращённых файлах нечего вносить.")
        record["difference"] = says
        (repo_root / section.table).write_text(text, encoding="utf-8")
        if isinstance(section, RoomTable):
            section.issue(repo_root)
        else:
            issue(repo_root, section)

    result = rebuild(write)
    record["applied"] = {"by": by, "at": datetime.now(UTC).isoformat()}
    _save(folder, record)
    return {**result, "record": record}


_PARTS = (
    ("changed", "Изменено"), ("new", "Новые точки"), ("removed", "Убрано"),
    ("refused", "Не принято"), ("look", "Посмотреть"),
    ("effect", "Что изменится в ведомости"),
    ("money", "Что изменится в закупке"),
    ("clashes", "Пересечения с другими разделами и домом"),
    ("cleared", "Пересечения, которые уйдут"),
)  # fmt: skip


def sections(says: dict[str, Any]) -> list[dict[str, Any]]:
    """The difference by its parts, each a title and its lines, for a screen."""
    return [
        {"key": key, "title": title, "lines": list(says[key])}
        for key, title in _PARTS
        if says.get(key)
    ]


def text(says: dict[str, Any]) -> str:
    """The difference for a person, by its parts."""
    out = []
    for part in sections(says):
        out += [f"{part['title']} ({len(part['lines'])}):", *(f"  {x}" for x in part["lines"])]
    return "\n".join(out) or "Разницы нет."
