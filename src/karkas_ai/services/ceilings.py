"""Ceilings counted from their table by rooms, the plan of the house and the lights of electrics.

A row of the table is a room's ceiling: its type, the level of its face from the clean floor,
the walls that get a curtain niche, the hatches and the air grilles, each by its pair of
distances (from the west and from the north wall). The lights are not repeated here: they are
the ceiling points of the electrical table, so a lamp moved there moves on the ceiling
sheets too. The reference table (`templates/sections/ceilings.json`, data) holds the types
with what a square metre of each takes and the depth every recessed device needs.
"""

from __future__ import annotations

import csv
import io
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation

from karkas_ai.services import base_plan, object_library, section_files
from karkas_ai.services.section_files import CEILING, Row, SectionFileError

TABLE = Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/pt_ceilings.csv")
OUT = Path("02_WORK_IN_PROGRESS/package_standard")
FILES = ("ПТ_потолки.xlsx", "ПТ_листы.pdf")
REFERENCE = Path(__file__).resolve().parents[3] / "templates" / "sections" / "ceilings.json"
WALLS = ("север", "юг", "запад", "восток")
COLUMNS = ("помещение", "тип", "отметка", "карниз", "ниша", "люки", "решётки", "примечание")
HEAD = (
    "Помещение", "Тип", "Отметка от пола, мм", "Карниз у стены", "Ниша, мм",
    "Люки: от западной × от северной, мм", "Решётки: от западной × от северной, мм", "Примечание",
)  # fmt: skip
NEAR_MM = 200  # a hatch or a grille closer to a light than this sits on it
Places = tuple[tuple[int, int], ...]


class CeilingError(SectionFileError):
    """The table cannot be read or counted; the text is for the person at the screen."""


def reference() -> dict[str, Any]:
    return dict(json.loads(REFERENCE.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class Ceiling:
    room: str
    kind: str  # the type by the reference table
    level: int = 0  # mm from the clean floor to the face; 0: the slab itself
    cornice: tuple[str, ...] = ()  # walls with a curtain niche
    niche: int = 0  # its width from the wall, mm
    hatches: Places = ()  # each: mm from the west wall, mm from the north wall
    grilles: Places = ()
    note: str = ""


def _places(text: str, where: str) -> Places:
    out = []
    for part in text.replace(";", ",").split(","):
        if not part.strip():
            continue
        pair = part.lower().replace("×", "x").replace("х", "x").split("x")
        try:
            along, across = (int(float(v)) for v in pair)
        except ValueError as exc:
            raise CeilingError(
                f"{where}: «{part.strip()}». Место пишут двумя числами: 300×900."
            ) from exc
        out.append((along, across))
    return tuple(out)


def _places_text(places: Places) -> str:
    return ", ".join(f"{a}×{b}" for a, b in places)


def rows_csv(rows: list[Ceiling]) -> str:
    out = io.StringIO()
    table = csv.writer(out, delimiter=";", lineterminator="\n")
    table.writerow(COLUMNS)
    for r in rows:
        table.writerow(
            [r.room, r.kind, r.level, ", ".join(r.cornice), r.niche]
            + [_places_text(r.hatches), _places_text(r.grilles), r.note]
        )
    return out.getvalue()


def parse_csv(text: str) -> list[Ceiling]:
    table = list(csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";"))
    if not table or tuple(c.strip() for c in table[0]) != COLUMNS:
        raise CeilingError("Столбцы таблицы потолков: " + ", ".join(COLUMNS) + ".")
    return _rows([[c.strip() for c in cells] for cells in table[1:]])


def _rows(table: list[list[str]]) -> list[Ceiling]:
    out = []
    for n, cells in enumerate(table, 2):
        cells = cells + [""] * (len(COLUMNS) - len(cells))
        if not any(cells):
            continue
        try:
            level, niche = (int(float(cells[i] or 0)) for i in (2, 4))
        except ValueError as exc:
            raise CeilingError(f"Строка {n}: отметка и ниша — целые числа, мм.") from exc
        sides = tuple(s.strip() for s in cells[3].replace(";", ",").split(",") if s.strip())
        wrong = [s for s in sides if s not in WALLS]
        if wrong:
            raise CeilingError(f"Строка {n}, «карниз»: «{wrong[0]}». Бывает: {', '.join(WALLS)}.")
        hatches = _places(cells[5], f"Строка {n}, «люки»")
        grilles = _places(cells[6], f"Строка {n}, «решётки»")
        out.append(Ceiling(cells[0], cells[1], level, sides, niche, hatches, grilles, cells[7]))
    return out


def read_table(name: str, data: bytes) -> list[Ceiling]:
    """The table as a person returned it: the sheet «Потолки» of the XLSX, or the CSV."""
    if not name.lower().endswith(".xlsx"):
        try:
            return parse_csv(data.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise CeilingError(f"«{name}»: таблица не в UTF-8.") from exc
    try:
        book = load_workbook(io.BytesIO(data), data_only=True)
    except Exception as exc:  # openpyxl raises several unrelated kinds
        raise CeilingError(f"«{name}» не читается как XLSX.") from exc
    if "Потолки" not in book.sheetnames:
        raise CeilingError(f"В «{name}» нет листа «Потолки».")
    keys = {str(kind["name"]): key for key, kind in reference()["types"].items()}
    table = []
    for line in book["Потолки"].iter_rows(min_row=2, max_col=len(COLUMNS), values_only=True):
        cells = ["" if v is None else str(v).strip() for v in line]
        cells[1] = keys.get(cells[1], cells[1])
        cells[2], cells[4] = (c[:-2] if c.endswith(".0") else c for c in (cells[2], cells[4]))
        table.append(cells)
    return _rows(table)


@dataclass(frozen=True)
class Ceilings:
    plan: dict[str, Any]
    rows: tuple[Ceiling, ...]
    lights: tuple[Row, ...]  # the ceiling points of the electrical table

    def room(self, name: str) -> dict[str, Any]:
        return dict(next(r for r in self.plan["rooms"] if str(r["name"]) == name))

    def of(self, name: str) -> list[Row]:
        return [p for p in self.lights if p.room == name]


def of_table(plan: dict[str, Any], rows: list[Ceiling], points: list[Row]) -> Ceilings:
    types = reference()["types"]
    order = {str(r["name"]): int(r["number"]) for r in plan["rooms"]}
    wrong = [f"нет помещения «{r.room}»" for r in rows if r.room not in order]
    wrong += [f"{r.room}: нет типа «{r.kind}»" for r in rows if r.kind not in types]
    twice = {r.room for r in rows if sum(x.room == r.room for x in rows) > 1}
    wrong += [f"{room}: строка повторяется" for room in sorted(twice)]
    if wrong:
        raise CeilingError("; ".join(wrong) + ".")
    return Ceilings(
        plan,
        tuple(sorted(rows, key=lambda r: order[r.room])),
        tuple(sorted((p for p in points if p.place == CEILING), key=lambda p: p.number)),
    )


def slab(c: Ceilings, row: Ceiling) -> int:
    """The slab over the room, mm from the room's own clean floor."""
    return round(base_plan.room_height(c.plan, c.room(row.room)))


def drop(c: Ceilings, row: Ceiling) -> int:
    """How far the face hangs below the slab; none for a ceiling that is the slab."""
    if not reference()["types"][row.kind]["suspended"] or not row.level:
        return 0
    return slab(c, row) - row.level


def _sides(c: Ceilings, row: Ceiling) -> dict[str, float]:
    x0, y0, x1, y1 = c.room(row.room)["rect"]
    return {"север": x1 - x0, "юг": x1 - x0, "запад": y1 - y0, "восток": y1 - y0}


def cornice_m(c: Ceilings, row: Ceiling) -> float:
    return sum(_sides(c, row)[side] for side in row.cornice) / 1000


def area_m2(c: Ceilings, row: Ceiling) -> float:
    """The face of the ceiling: the room without its curtain niches."""
    return float(c.room(row.room)["area_m2"]) - cornice_m(c, row) * row.niche / 1000


def in_cornice(c: Ceilings, row: Ceiling, p: Row) -> bool:
    """The light lies inside a curtain niche of its room."""
    x0, y0, x1, y1 = c.room(row.room)["rect"]
    near = {
        "север": p.across, "юг": (y1 - y0) - p.across,
        "запад": p.along, "восток": (x1 - x0) - p.along,
    }  # fmt: skip
    return any(near[side] < row.niche for side in row.cornice)


def _off(p: Row, along: float, across: float) -> float:
    """How far a place is from a light, mm; a track or a strip is measured along its length."""
    half = p.length / 2
    dx, dy = abs(p.along - along), abs(p.across - across)
    if p.turn == 90:
        dy = max(dy - half, 0)
    else:
        dx = max(dx - half, 0)
    return max(dx, dy)


def name_of(point: Row) -> str:
    return str(object_library.library().get(point.key, {}).get("name", point.key))


def materials(c: Ceilings) -> list[tuple[str, str, float]]:
    ref = reference()
    out: dict[tuple[str, str], float] = {}

    def add(name: str, unit: str, n: float) -> None:
        if n:
            out[(name, unit)] = out.get((name, unit), 0) + n

    for row in c.rows:
        kind = ref["types"][row.kind]
        sides = _sides(c, row)
        around = (sides["север"] + sides["запад"]) * 2 / 1000
        for name, (unit, per) in kind["per_m2"].items():
            add(name, unit, area_m2(c, row) * per)
        for name, (unit, per) in kind["per_m"].items():
            add(name, unit, around * per)
        add(str(ref["extras"]["cornice"]), "м", cornice_m(c, row))
        add(str(ref["extras"]["hatch"]), "шт", len(row.hatches))
        add(str(ref["extras"]["grille"]), "шт", len(row.grilles))
        for p in c.of(row.room):
            hidden = p.key in ref["in_niche"] and in_cornice(c, row, p)
            if p.key in ("track", "led_strip") and not hidden:
                add(str(ref["extras"][p.key]), "м", p.length / 1000)
    return [
        (name, unit, math.ceil(n) if unit == "шт" else round(n, 1))
        for (name, unit), n in out.items()
    ]


def remarks(c: Ceilings) -> list[str]:
    ref = reference()
    depth = ref["depth_mm"]
    out = [
        f"{room['name']}: в таблице потолков нет строки"
        for room in sorted(c.plan["rooms"], key=lambda r: int(r["number"]))
        if str(room["name"]) not in {r.room for r in c.rows}
    ]
    for row in c.rows:
        hangs, top = drop(c, row), slab(c, row)
        if ref["types"][row.kind]["suspended"] and not 0 < hangs < 600:
            out.append(f"{row.room}: отметка {row.level} при плите на {top} — проверить")
        for p in c.of(row.room):
            need = int(depth.get(p.key, 0))
            if need > hangs:
                out.append(
                    f"{row.room}, № {p.number} {name_of(p)}: над потолком {hangs} мм, "
                    f"прибору нужно {need}"
                )
            if p.key not in ref["in_niche"] and in_cornice(c, row, p):
                out.append(f"{row.room}, № {p.number} {name_of(p)}: попадает в нишу карниза")
        x0, y0, x1, y1 = c.room(row.room)["rect"]
        for word, places in (("люк", row.hatches), ("решётка", row.grilles)):
            for n, (along, across) in enumerate(places, 1):
                if not (0 < along < x1 - x0 and 0 < across < y1 - y0):
                    out.append(f"{row.room}, {word} {n}: место {along}×{across} вне помещения")
                on = [p.number for p in c.of(row.room) if _off(p, along, across) < NEAR_MM]
                if on:
                    out.append(f"{row.room}, {word} {n}: попадает на светильник № {on[0]}")
    return [*out, str(ref["slab_note"]).format(level=round(float(c.plan.get("ceiling") or 2700)))]


def table_xlsx(rows: list[Ceiling]) -> bytes:
    """The table for a person: names of the types to choose from, how to fill it."""
    types = reference()["types"]
    wb = Workbook()
    ws = wb.worksheets[0]
    ws.title = "Потолки"
    ws.append(list(HEAD))
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    for r in rows:
        ws.append(
            [r.room, types[r.kind]["name"], r.level or None, ", ".join(r.cornice) or None]
            + [r.niche or None, _places_text(r.hatches) or None]
            + [_places_text(r.grilles) or None, r.note or None]
        )
    for letter, width in zip("ABCDEFGH", (24, 52, 14, 18, 10, 22, 22, 48), strict=True):
        ws.column_dimensions[letter].width = width
    kinds = wb.create_sheet("Типы")
    kinds.append(["Тип", "Ключ"])
    for key, kind in types.items():
        kinds.append([kind["name"], key])
    kinds.column_dimensions["A"].width = 56
    check = DataValidation(type="list", formula1=f"=Типы!$A$2:$A${len(types) + 1}")
    ws.add_data_validation(check)
    check.add(f"B2:B{len(rows) + 50}")
    how = wb.create_sheet("Как заполнять")
    for line in (
        "Одна строка — потолок одного помещения.",
        "«Отметка» — от чистого пола до лица потолка, мм. Пусто — потолок по плите.",
        "«Карниз у стены» — стены с нишей под карниз: север, юг, запад, восток, через запятую.",
        "«Ниша» — ширина ниши карниза от стены, мм.",
        "«Люки» и «Решётки» — место каждого двумя числами, мм: от западной стены × от северной. "
        "Несколько — через запятую: 300×900, 1500×900.",
        "Светильники сюда не вносят: они в таблице электрики, на листах потолка стоят оттуда.",
    ):
        how.append([line])
    how.column_dimensions["A"].width = 110
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _line(c: Ceilings, row: Ceiling) -> str:
    kind = reference()["types"][row.kind]["name"]
    return f"{row.room}: {kind}" + (f", отметка {row.level}" if drop(c, row) else "")


_FIELDS = (
    ("kind", "тип"), ("level", "отметка"), ("cornice", "карниз"), ("niche", "ниша"),
    ("hatches", "люки"), ("grilles", "решётки"), ("note", "примечание"),
)  # fmt: skip


def _shown(field: str, value: Any) -> str:
    if field == "kind":
        return str(reference()["types"][value]["name"])
    if field in ("hatches", "grilles"):
        return _places_text(value) or "нет"
    if field == "cornice":
        return ", ".join(value) or "нет"
    return str(value) if value not in ("", 0) else "нет"


def compare(
    plan: dict[str, Any], now: list[Ceiling], back: list[Ceiling], points: list[Row]
) -> dict[str, Any]:  # noqa: E501
    """What a returned table changes, in words, and what it does to the materials."""
    after = of_table(plan, back, points)
    before = of_table(plan, now, points)
    was = {r.room: r for r in now}
    says: dict[str, Any] = {"changed": [], "new": [], "removed": [], "refused": [], "look": []}
    for row in after.rows:
        old = was.get(row.room)
        if old is None:
            says["new"].append(_line(after, row))
        elif old != row:
            says["changed"].append(
                f"{row.room}: "
                + "; ".join(
                    f"{word} {_shown(f, getattr(old, f))} → {_shown(f, getattr(row, f))}"
                    for f, word in _FIELDS
                    if getattr(old, f) != getattr(row, f)
                )
            )
    gone = [r.room for r in before.rows if r.room not in {x.room for x in back}]
    says["look"] += [
        f"{room}: в возвращённой таблице строки нет, прежняя остаётся" for room in gone
    ]
    a = {name: (unit, n) for name, unit, n in materials(before)}
    b = {name: (unit, n) for name, unit, n in materials(after)}
    old_remarks = set(remarks(before))
    says["effect"] = [
        f"{name}: {a.get(name, ('', 0))[1]:g} → {b.get(name, ('', 0))[1]:g} "
        f"{(b.get(name) or a[name])[0]}"
        for name in sorted({*a, *b})
        if a.get(name) != b.get(name)
    ] + [f"Проверить: {x}" for x in remarks(after) if x not in old_remarks]
    return says


def _points(repo_root: Path) -> list[Row]:
    from karkas_ai.services import sections

    table = repo_root / sections.ELECTRICS.table
    return section_files.parse_csv(table.read_text(encoding="utf-8")) if table.is_file() else []


def compare_files(repo_root: Path, files: list[Path]) -> tuple[str, dict[str, Any]]:
    """The table to write and what the returned file changes; rooms it leaves out stay."""
    if len(files) != 1 or files[0].suffix.lower() not in (".xlsx", ".csv"):
        raise CeilingError("Потолки возвращают одной таблицей: XLSX или CSV.")
    back = read_table(files[0].name, files[0].read_bytes())
    now = parse_csv((repo_root / TABLE).read_text(encoding="utf-8"))
    says = compare(base_plan.load(repo_root), now, back, _points(repo_root))
    kept = [r for r in now if r.room not in {x.room for x in back}]
    return rows_csv([*back, *kept]), {"points": len(back) + len(kept), **says}


def count(text: str) -> int:
    return len(parse_csv(text))


def load(repo_root: Path) -> Ceilings:
    """The ceilings of the object as its tables stand now."""
    rows = parse_csv((repo_root / TABLE).read_text(encoding="utf-8"))
    return of_table(base_plan.load(repo_root), rows, _points(repo_root))


def issue(repo_root: Path) -> Ceilings:
    """The table for a person and the sheets, made from the tables as they are now."""
    from karkas_ai.services import ceiling_sheets

    c = load(repo_root)
    out = repo_root / OUT
    out.mkdir(parents=True, exist_ok=True)
    (out / FILES[0]).write_bytes(table_xlsx(list(c.rows)))
    title = str(base_plan.load(repo_root).get("name") or "Старый дом")
    (out / FILES[1]).write_bytes(ceiling_sheets.sheets_pdf(c, title))
    return c
