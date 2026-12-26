"""The sections of the object's package: what each one's table, drawing and sheets are made of.

A section is a table of points and a drawing by one standard (`services/section_files.py`),
taken and returned the same way (`services/section_return.py`). What differs is here: the
letters, the table's place, the catalog of devices, what is counted from the table.

A part kept as a table by rooms (ceilings) is taken and returned the same way, without a
drawing: `RoomTable` names how its returned table is compared and its files are made.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from karkas_ai.services import ceilings, electrical, object_library, plumbing, section_files
from karkas_ai.services.section_files import Row, Standard

Rows = list[Row]
Plan = dict[str, Any]


@dataclass(frozen=True)
class Section:
    key: str
    name: str
    standard: Standard
    table: Path
    package: str  # the contractor's package counted from the table
    catalog: Callable[[], dict[str, dict[str, Any]]]
    lines: Callable[[], dict[str, str]]  # what the column «линия» may hold: key → name
    sheets: Callable[[Plan, Rows], bytes]  # the fitter's sheets, PDF
    effect: Callable[[Plan, Rows, Rows], list[str]]  # what a change does to the materials
    words: tuple[str, str, str] = ("точка", "точки", "точек")  # 1, 2 and 5 rows of the table
    about: str = ""  # what the table holds, for the person who takes the files
    led_by: tuple[str, ...] = ()  # sections of the team that lead it, beside its table's own

    def file(self, what: str) -> str:
        """The name of a file given out: `ЭО_точки.xlsx`."""
        return f"{self.standard.code}_{what}"

    @property
    def files(self) -> tuple[str, ...]:
        return (self.file("точки.xlsx"), self.file("план.dxf"), self.file("листы.pdf"))

    accepts = (".xlsx", ".csv", ".dxf")
    returned = "Возвращается таблица, чертёж или оба."

    def count(self, text: str) -> int:
        return len(section_files.parse_csv(text))


@dataclass(frozen=True)
class RoomTable:
    """A part of the package kept as a table by rooms, with no drawing of its own."""

    key: str
    name: str
    table: Path
    files: tuple[str, ...]
    count: Callable[[str], int]  # rows in the table's text
    # the table to write and what the returned files change
    compare: Callable[[Path, list[Path]], tuple[str, dict[str, Any]]]
    issue: Callable[[Path], object]  # the files for a person, from the tables as they are
    follows: tuple[str, ...] = ()  # sections whose change remakes its files
    words: tuple[str, str, str] = ("помещение", "помещения", "помещений")
    about: str = ""
    package: str = ""  # the contractor's package counted from the table, if any
    led_by: tuple[str, ...] = ()  # sections of the team that lead it, beside its table's own
    accepts: tuple[str, ...] = (".xlsx", ".csv")
    returned: str = "Возвращается таблица."


def _effect(
    count: Callable[[Plan, Rows], Any],
    materials: Callable[[Any], list[tuple[str, str, float]]],
    remarks: Callable[[Any], list[str]],
) -> Callable[[Plan, Rows, Rows], list[str]]:
    def effect(plan: Plan, was: Rows, now: Rows) -> list[str]:
        """What the change does to the list of materials, and the new remarks of the check."""
        before, after = count(plan, was), count(plan, now)
        a = {name: (unit, n) for name, unit, n in materials(before)}
        b = {name: (unit, n) for name, unit, n in materials(after)}
        out = [
            f"{name}: {a.get(name, ('', 0))[1]:g} → {b.get(name, ('', 0))[1]:g} "
            f"{(b.get(name) or a[name])[0]}"
            for name in sorted({*a, *b})
            if a.get(name) != b.get(name)
        ]
        old = set(remarks(before))
        return out + [f"Проверить: {x}" for x in remarks(after) if x not in old]

    return effect


def _electrical_lines() -> dict[str, str]:
    return {key: str(group["name"]) for key, group in electrical.rules()["groups"].items()}


def _electrical_sheets(plan: Plan, rows: Rows) -> bytes:
    from karkas_ai.services import electrical_sheets

    return electrical_sheets.sheets_pdf(electrical.of_table(plan, rows), "Старый дом")


def _water_sheets(plan: Plan, rows: Rows) -> bytes:
    from karkas_ai.services import plumbing_sheets

    return plumbing_sheets.sheets_pdf(plumbing.of_table(plan, rows), "Старый дом")


ELECTRICS = Section(
    key="electrics",
    name="Электрика",
    standard=section_files.ELECTRICS,
    table=Path("02_WORK_IN_PROGRESS/D02_Electrical_Automation/eo_points.csv"),
    package="PKG_01_Electrical",
    catalog=object_library.library,
    lines=_electrical_lines,
    sheets=_electrical_sheets,
    effect=_effect(electrical.of_table, electrical.materials, electrical.remarks),
    about="Место, прибор, высота, линия щита.",
)
WATER = Section(
    key="water",
    name="Вода и отопление",
    standard=section_files.WATER,
    table=Path("02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing/vk_points.csv"),
    package="PKG_02_MEP_HVAC",
    catalog=plumbing.catalog,
    lines=dict,
    sheets=_water_sheets,
    effect=_effect(plumbing.of_table, plumbing.materials, plumbing.remarks),
    words=("прибор", "прибора", "приборов"),
    about="Приборы с выводами воды и канализации, радиаторы, коллекторы, вводы.",
)
CEILINGS = RoomTable(
    key="ceilings",
    name="Потолки",
    table=ceilings.TABLE,
    files=ceilings.FILES,
    count=ceilings.count,
    compare=ceilings.compare_files,
    issue=ceilings.issue,
    follows=("electrics",),
    package="PKG_04_General_Works",
    about="Тип, отметка, ниши карниза, люки и решётки. Светильники берутся из электрики.",
    led_by=("design",),
)
ALL = (ELECTRICS, WATER)  # the sections of points
TABLES = (CEILINGS,)
PARTS: tuple[Section | RoomTable, ...] = (*ALL, *TABLES)


def plural(n: int, one: str, few: str, many: str) -> str:
    """122 точки, 121 точка, 125 точек."""
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} {one}"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} {few}"
    return f"{n} {many}"


def leads(part: Section | RoomTable) -> set[str]:
    """The sections of the team whose people take and return this part."""
    return {part.table.parts[1], *part.led_by}


def by_key(key: str) -> Section | RoomTable:
    for section in PARTS:
        if section.key == key:
            return section
    raise section_files.SectionFileError(f"Раздела «{key}» нет.")
