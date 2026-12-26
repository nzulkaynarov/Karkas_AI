"""What to buy for the sections that lie over an object of the plot.

The contractor's packages are counted for the house. An object has no package yet, but its
tables already say what its electrics and water take: the same lists the sheets carry, priced
by the same assumed prices as the house's (`eo_prices.json`, `vk_prices.json`: data). What a
table cannot count (the line across the plot to the object's panel, the pipe to its water
input) is a row of `purchase` in the object's own rules beside the table, with its note.

The file is made anew every time a section's files are (`section_return.issue`), so it never
lags behind the table. A material without a price is listed without one and named as such:
nothing is guessed here.
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from karkas_ai.services import object_plan, section_files, sections

FILE = "закупка.xlsx"
HEAD = ["№", "Наименование", "Ед.", "Количество", "Цена, USD", "Сумма, USD", "Примечание"]
ASSUMED = "Цены — допущение для черновика: цену называет поставщик."
SHEET = {"electrics": "Электрика", "water": "Вода и канализация"}


@dataclass(frozen=True)
class Line:
    name: str
    unit: str
    quantity: float
    price: float | None  # nobody named a price: the line is listed without a sum
    note: str = ""


@dataclass(frozen=True)
class Part:
    key: str  # the section's own key: electrics, water
    title: str
    lines: tuple[Line, ...]

    @property
    def total(self) -> float:
        return round(sum(x.quantity * x.price for x in self.lines if x.price is not None), 2)

    @property
    def unpriced(self) -> list[str]:
        return [x.name for x in self.lines if x.price is None]


def file(name: str) -> str:
    """The name of the object's purchase list: `<object>_закупка.xlsx`."""
    return f"{object_plan.slug(name)}_{FILE}"


def price_of(prices: dict[str, Any], name: str) -> float | None:
    """The price of a material by its name; a name that ends with a size takes its kind's."""
    if name in prices:
        return float(prices[name])
    kinds = [key for key in prices if not key.startswith("$") and name.startswith(key + " ")]
    return float(prices[max(kinds, key=len)]) if kinds else None


def _more(said: dict[str, Any]) -> list[Line]:
    """The rows the object's rules add: what its table cannot count."""
    out = []
    for row in said.get("purchase", []):
        price = row.get("price")
        out.append(
            Line(
                str(row["name"]),
                str(row.get("unit", "шт")),
                float(row.get("quantity", 1)),
                None if price is None else float(price),
                str(row.get("note", "")),
            )
        )
    return out


def of(repo_root: Path, name: str) -> list[Part]:
    """The purchase of every section that lies over the object, as its tables are now."""
    plan = object_plan.load(repo_root, name)
    out = []
    for section in sections.objects(repo_root, name):
        rows = section_files.parse_csv((repo_root / section.table).read_text(encoding="utf-8"))
        path = repo_root / section.prices
        prices = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        counted = [
            Line(material, unit, n, price_of(prices, material))
            for material, unit, n in section.materials(plan, rows)
            if n
        ]
        key = section.key.partition("@")[0]
        lines = (*counted, *_more(section.said()))
        out.append(Part(key, SHEET.get(key, section.name.partition(" · ")[0]), lines))
    return out


def total(parts: list[Part]) -> float:
    return round(sum(part.total for part in parts), 2)


def words(parts: list[Part]) -> str:
    """One line for the object's row: what the sections take, and what has no price yet."""
    if not parts:
        return ""
    names = "; ".join(part.title.lower() for part in parts)
    money = f"{total(parts):,.0f}".replace(",", " ")
    missing = sum(len(part.unpriced) for part in parts)
    rest = (
        f"; без цены — {sections.plural(missing, 'строка', 'строки', 'строк')}" if missing else ""
    )
    return f"Материалы разделов ({names}): {money} USD по ценам-допущениям{rest}."


def xlsx(parts: list[Part], title: str) -> bytes:
    """One sheet for each section with live sums, and the sheet that adds them up."""
    book = Workbook()
    summary = book.worksheets[0]
    summary.title = "Итог"
    summary.append([f"{title}: что купить для разделов"])
    summary.append([ASSUMED])
    summary.append([])
    summary.append(["Раздел", "Сумма, USD", "Строк без цены"])
    bold = Font(bold=True)
    for cell in summary[4]:
        cell.font = bold
    summary["A1"].font = bold
    for part in parts:
        sheet = book.create_sheet(part.title)
        sheet.append(HEAD)
        for cell in sheet[1]:
            cell.font = bold
        lines = [x for x in part.lines if x.quantity]
        for n, line in enumerate(lines, 1):
            row = n + 1
            sheet.append(
                [
                    n,
                    line.name,
                    line.unit,
                    line.quantity,
                    line.price,
                    f"=D{row}*E{row}" if line.price is not None else None,
                    line.note or ("цена не названа" if line.price is None else ""),
                ]
            )
        for line in (x for x in part.lines if not x.quantity):  # named, counted elsewhere
            sheet.append(["", line.name, line.unit, 0, None, None, line.note])
        last = len(part.lines) + 1
        sheet.append(["", "Итого", "", "", "", f"=SUM(F2:F{last})" if last > 1 else 0, ""])
        for cell in sheet[last + 1]:
            cell.font = bold
        for column, width in zip("ABCDEFG", (5, 58, 7, 12, 11, 12, 60), strict=True):
            sheet.column_dimensions[column].width = width
        for cells in sheet.iter_rows(min_row=2, min_col=7, max_col=7):
            cells[0].alignment = Alignment(wrap_text=True, vertical="top")
        sheet.freeze_panes = "A2"
        summary.append([part.title, f"='{part.title}'!F{last + 1}", len(part.unpriced)])
    first, end = 5, 4 + len(parts)
    summary.append(["Итого", f"=SUM(B{first}:B{end})" if parts else 0, ""])
    for cell in summary[end + 1]:
        cell.font = bold
    for n, width in enumerate((44, 14, 16), 1):
        summary.column_dimensions[get_column_letter(n)].width = width
    data = io.BytesIO()
    book.save(data)
    return data.getvalue()


def write(repo_root: Path, name: str) -> Path | None:
    """Make the object's purchase list anew beside its files; without sections there is none."""
    path = repo_root / object_plan.OUT / object_plan.slug(name) / file(name)
    parts = of(repo_root, name)
    if not parts:
        path.unlink(missing_ok=True)
        return None
    path.write_bytes(xlsx(parts, name))
    return path
