"""The sections of the object's package: what each one's table, drawing and sheets are made of.

A section is a table of points and a drawing by one standard (`services/section_files.py`),
taken and returned the same way (`services/section_return.py`). What differs is here: the
letters, the table's place, the catalog of devices, what is counted from the table.

A part kept as a table by rooms (ceilings) is taken and returned the same way, without a
drawing: `RoomTable` names how its returned table is compared and its files are made.

A section also lies over an object of the plot that stands by a file of its own
(`for_object`): the same standard and count over the object's plan, with a table in the
object's folder beside the house's (`…/<object>/eo_points.csv`) and, beside that table, what
the object has of its own instead of the house's (`eo_rules.json`: the lines of its panel,
its input, what to check, how it is called on the sheets). Its key is `electrics@<object>`.

A section may also be kept wholly as data (`templates/sections/parts/<key>.json`, read anew
after an edit; counted by `services/counted.py`): its letters, layers, signs, devices, lines
and checks are a record, so a new section is added without code. `ALL` and `PARTS` name the
sections of code first, then the ones kept as data.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from karkas_ai.services import (
    ceilings,
    counted,
    electrical,
    object_library,
    object_plan,
    plumbing,
    section_files,
)
from karkas_ai.services.section_files import Row, Standard
from karkas_ai.services.site_freshness import own_programs

Rows = list[Row]
Plan = dict[str, Any]
Said = Callable[[], dict[str, Any]]  # what an object has of its own, read when it is asked
HOUSE = "Старый дом"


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
    materials: Callable[[Plan, Rows], list[tuple[str, str, float]]]  # what to buy: name, unit, n
    prices: Path  # the assumed price of each material by its name (data)
    said: Callable[[], dict[str, Any]] = dict  # an object's own rules instead of the house's
    words: tuple[str, str, str] = ("точка", "точки", "точек")  # 1, 2 and 5 rows of the table
    about: str = ""  # what the table holds, for the person who takes the files
    led_by: tuple[str, ...] = ()  # sections of the team that lead it, beside its table's own
    object: str = ""  # the object of the plot it lies over; empty: the house
    data: dict[str, Any] | None = None  # the record of a section kept as data

    def file(self, what: str) -> str:
        """The name of a file given out: `ЭО_точки.xlsx`, an object's under its own name."""
        own = f"{object_plan.slug(self.object)}_" if self.object else ""
        return f"{own}{self.standard.code}_{what}"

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


def _named(plan: Plan, title: str) -> str:
    """The building's name on the sheets: the plan's own where it names its building."""
    return str(plan.get("name") or title)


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


def _electrics(title: str = HOUSE, said: Said = dict) -> dict[str, Any]:
    """What is counted from a table of electrical points, for the house or for an object."""

    def count(plan: Plan, rows: Rows) -> electrical.Electrics:
        return electrical.of_table(plan, rows, said=said())

    def lines() -> dict[str, str]:
        groups = {**electrical.rules(), **said()}["groups"]
        return {key: str(group["name"]) for key, group in groups.items()}

    def sheets(plan: Plan, rows: Rows) -> bytes:
        from karkas_ai.services import electrical_sheets

        return electrical_sheets.sheets_pdf(count(plan, rows), _named(plan, title))

    return {
        "lines": lines,
        "sheets": sheets,
        "effect": _effect(count, electrical.materials, electrical.remarks),
        "materials": lambda plan, rows: electrical.materials(count(plan, rows)),
        "said": said,
    }


def _water(title: str = HOUSE, said: Said = dict) -> dict[str, Any]:
    """What is counted from a table of water fixtures, for the house or for an object."""

    def count(plan: Plan, rows: Rows) -> plumbing.Plumbing:
        return plumbing.of_table(plan, rows, said())

    def sheets(plan: Plan, rows: Rows) -> bytes:
        from karkas_ai.services import plumbing_sheets

        return plumbing_sheets.sheets_pdf(count(plan, rows), _named(plan, title))

    return {
        "lines": dict,
        "sheets": sheets,
        "effect": _effect(count, plumbing.materials, plumbing.remarks),
        "materials": lambda plan, rows: plumbing.materials(count(plan, rows)),
        "said": said,
    }


ELECTRICS = Section(
    key="electrics",
    name="Электрика",
    standard=section_files.ELECTRICS,
    table=Path("02_WORK_IN_PROGRESS/D02_Electrical_Automation/eo_points.csv"),
    package="PKG_01_Electrical",
    prices=Path("02_WORK_IN_PROGRESS/D02_Electrical_Automation/eo_prices.json"),
    catalog=object_library.library,
    about="Место, прибор, высота, линия щита.",
    **_electrics(),
)
WATER = Section(
    key="water",
    name="Вода и отопление",
    standard=section_files.WATER,
    table=Path("02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing/vk_points.csv"),
    package="PKG_02_MEP_HVAC",
    prices=Path("02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing/vk_prices.json"),
    catalog=plumbing.catalog,
    words=("прибор", "прибора", "приборов"),
    about="Приборы с выводами воды и канализации, радиаторы, коллекторы, вводы.",
    **_water(),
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
CODED = (ELECTRICS, WATER)  # the sections of points counted by code of their own
TABLES = (CEILINGS,)
#: A section over an object: how it is counted, and the file of the object's own rules.
_OBJECT: dict[str, tuple[Callable[[str, Said], dict[str, Any]], str]] = {
    ELECTRICS.key: (_electrics, "eo_rules.json"),
    WATER.key: (_water, "vk_rules.json"),
}
_ROOT = Path(__file__).resolve().parents[3]  # the records of data are the code's own templates
_kept: tuple[tuple[tuple[str, float], ...], tuple[Section, ...]] = ((), ())


def _counted(record: dict[str, Any], title: str = HOUSE, said: Said = dict) -> dict[str, Any]:
    """What is counted from the table of a section kept as data."""

    def count(plan: Plan, rows: Rows) -> counted.Counted:
        return counted.of_table(plan, rows, record, said())

    def lines() -> dict[str, str]:
        spec = counted.spec_of(record, said())
        return {key: str(line["name"]) for key, line in spec["lines"].items()}

    def sheets(plan: Plan, rows: Rows) -> bytes:
        from karkas_ai.services import counted_sheets

        return counted_sheets.sheets_pdf(count(plan, rows), _named(plan, title))

    return {
        "lines": lines,
        "sheets": sheets,
        "effect": _effect(count, counted.materials, counted.remarks),
        "materials": lambda plan, rows: counted.materials(count(plan, rows)),
        "said": said,
    }


def _of_record(record: dict[str, Any]) -> Section:
    words = tuple(record.get("plural") or ("точка", "точки", "точек"))
    return Section(
        key=str(record["key"]),
        name=str(record["name"]),
        standard=counted.standard(record),
        table=Path(str(record["table"])),
        package="",  # no contractor's package is counted from a section of data yet
        prices=Path(str(record.get("prices") or f"{record['table']}.prices.json")),
        catalog=lambda: counted.catalog(record),
        words=(str(words[0]), str(words[1]), str(words[2])),
        about=str(record.get("about") or ""),
        led_by=tuple(str(x) for x in record.get("led_by") or ()),
        data=record,
        **_counted(record),
    )


def kept() -> tuple[Section, ...]:
    """The sections kept as data, read anew when a record changes.

    A record that does not read, or one that takes the key or the letters of another
    section, is left out and named by `refused()`: the other sections go on working.
    """
    global _kept
    folder = _ROOT / counted.PARTS
    seen = tuple((p.name, p.stat().st_mtime) for p in sorted(folder.glob("*.json")))
    if seen != _kept[0] or not seen:
        _kept = (seen, tuple(section for section, _ in _read_kept() if section is not None))
    return _kept[1]


def _read_kept() -> list[tuple[Section | None, str]]:
    """Each record as a section, or the reason it is refused."""
    out: list[tuple[Section | None, str]] = []
    keys = {s.key for s in (*CODED, *TABLES)} | {"base", "object"}
    codes = {s.standard.code for s in CODED} | {"ПТ", "АР"}
    tables = {s.table.name for s in (*CODED, *TABLES)}
    for path in sorted((_ROOT / counted.PARTS).glob("*.json")):
        try:
            record = counted.read(path)
            taken = [
                f"{what} «{value}» уже занято"
                for what, value, held in (
                    ("ключ", str(record["key"]), keys),
                    ("буквы", str(record["code"]), codes),
                    ("имя таблицы", Path(str(record["table"])).name, tables),
                )
                if value in held
            ]
            if "@" in str(record["key"]):
                taken.append("в ключе не может быть «@»")
            if taken:
                raise counted.CountedError(f"Запись раздела «{path.name}»: {'; '.join(taken)}.")
            section = _of_record(record)
        except (counted.CountedError, KeyError, TypeError, ValueError) as exc:
            out.append((None, str(exc) or f"Запись раздела «{path.name}» не читается."))
            continue
        keys.add(section.key)
        codes.add(section.standard.code)
        tables.add(section.table.name)
        out.append((section, ""))
    out.sort(key=lambda item: int((item[0].data or {}).get("order") or 100) if item[0] else 0)
    return out


def refused() -> list[str]:
    """Why a record of data is not a section now, for the one who edits it."""
    return [why for section, why in _read_kept() if section is None]


def points() -> tuple[Section, ...]:
    """Every section of points of the house: the coded ones, then the ones kept as data."""
    return (*CODED, *kept())


def house() -> tuple[Section | RoomTable, ...]:
    """Every part of the house that is taken and returned."""
    return (*points(), *TABLES)


def __getattr__(name: str) -> Any:
    # `sections.ALL` and `sections.PARTS` are read at every use: a record of data may have
    # been added or edited since the process started.
    if name == "ALL":
        return points()
    if name == "PARTS":
        return house()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def for_object(section: Section, name: str, repo_root: Path | None = None) -> Section:
    """The section laid over an object of the plot: its own table, files and rules.

    Without `repo_root` the object's own rules are not read: enough to name the section.
    """
    count, rules = _rules_of(section)
    table = section.table.parent / object_plan.slug(name) / section.table.name

    def said() -> dict[str, Any]:
        path = repo_root / table.with_name(rules) if repo_root is not None else None
        if path is None or not path.is_file():
            return {}
        return dict(json.loads(path.read_text(encoding="utf-8")))

    return replace(
        section,
        key=f"{section.key}@{name}",
        name=f"{section.name} · {name}",
        table=table,
        package="",  # no contractor's package is counted from an object's table yet
        object=name,
        **count(name, said),
    )


def _rules_of(section: Section) -> tuple[Callable[[str, Said], dict[str, Any]], str]:
    """How a section is counted and the name of the file of an object's own rules."""
    if section.data is None:
        return _OBJECT[section.key.partition("@")[0]]
    record = section.data

    def count(title: str, said: Said) -> dict[str, Any]:
        return _counted(record, title, said)

    return count, f"{section.table.stem.split('_')[0]}_rules.json"


def own(part: Section | RoomTable, repo_root: Path | None) -> Section | RoomTable:
    """The house's section with what this object says for itself.

    The rules beside the code are the defaults of every object. An object whose house is
    counted otherwise keeps a file of rules beside the section's table (`eo_rules.json`,
    `vk_rules.json`, `<letters>_rules.json`: the file an object of the plot keeps too), read
    anew at every count. Without the file the section is the shared one.
    """
    if repo_root is None or not isinstance(part, Section) or part.object:
        return part
    count, rules = _rules_of(part)
    path = repo_root / part.table.with_name(rules)
    if not path.is_file():
        if part.key != ELECTRICS.key or own_programs(repo_root, part.package):
            return part
        # The shared electrical rules also name what the first house buys beside its table
        # (its panels, its smart home, its lots): that part is read by that house's own
        # programs, and a house without them does not take it over, like an object of the plot.
        return replace(part, **count(HOUSE, lambda: {"$comment": "общие правила"}))

    def said() -> dict[str, Any]:
        if not path.is_file():
            return {}
        return dict(json.loads(path.read_text(encoding="utf-8")))

    return replace(part, **count(HOUSE, said))


def objects(repo_root: Path, name: str | None = None) -> tuple[Section, ...]:
    """The sections that lie over objects of the plot: those whose tables exist."""
    out = []
    for each in object_plan.standing(repo_root):
        if name is not None and each != name:
            continue
        for section in points():
            own = for_object(section, each, repo_root)
            if (repo_root / own.table).is_file():
                out.append(own)
    return tuple(out)


def parts(repo_root: Path) -> tuple[Section | RoomTable, ...]:
    """Every part that is taken and returned: the house's, then the objects' sections."""
    return (*(own(part, repo_root) for part in house()), *objects(repo_root))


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


def by_key(key: str, repo_root: Path | None = None) -> Section | RoomTable:
    """A part by its key; `electrics@<object>` is the section over that object."""
    base, _, name = key.partition("@")
    for section in house():
        if section.key != base:
            continue
        if not name:
            return own(section, repo_root)
        if isinstance(section, Section):
            return for_object(section, name, repo_root)
    raise section_files.SectionFileError(f"Раздела «{key}» нет.")
