"""A contractor's package counted from the tables of its sections, for any object.

The pilot counts its packages by programs written for that one house. Any other object has
none: its package is the same four documents made here from what the object already keeps —
the plan of the house, the tables of the sections and their price tables. The list of
materials is the sections' purchase (`section_cost.lines`), the drawings are the sections'
own sheets, the bindings are the rows of the tables, and the task names what is asked and
what a licensed engineer signs (`templates/packages.json`, data).

A section of code names its package itself; a section kept as data names it in its record
(`package`). On an object that counts the package by programs of its own such a record is
left alone: its points are still counted there by the programs.
"""

from __future__ import annotations

import html
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from pypdf import PdfReader, PdfWriter
from weasyprint import HTML

from karkas_ai.glossary import PACKAGE_NAMES
from karkas_ai.services import base_plan, section_cost, section_files, sections
from karkas_ai.services.section_files import Row
from karkas_ai.services.sections import Section
from karkas_ai.services.site_freshness import own_programs

NOTES = Path("templates/packages.json")
HEAD = (
    "Артикул (SKU)",
    "Наименование позиции",
    "Бренд / Стандарт",
    "Очередь закупки",
    "Ед. изм.",
    "Количество (Qty)",
    "Ориент. цена, USD [ASSUMPTION]",
    "Сумма, USD",
    "Примечание / Зона",
    "Когда покупать",
)
ASSUMED = "Цены — допущение для черновика: цену называет поставщик. Работа бригады не входит."
CSS = """
@page { size: A4; margin: 13mm 13mm 30mm }
body { font: 9pt/1.4 "DejaVu Sans", sans-serif; color: #1b1a17; margin: 0 }
h1 { font-size: 14pt; margin: 0 0 1mm }
h2 { font-size: 11pt; margin: 5mm 0 1.5mm; break-after: avoid }
.sub { color: #55524b; margin: 0 0 3mm }
table { border-collapse: collapse; width: 100% }
tr { break-inside: avoid }
td, th { border: .2mm solid #b8b4ab; padding: 1mm 1.6mm; text-align: left; vertical-align: top }
th { background: #f0eee9 }
.n { text-align: right; white-space: nowrap }
ul { margin: 0; padding-left: 5mm }
"""


@dataclass(frozen=True)
class Part:
    """One section of the package as its table stands now."""

    section: Section
    plan: dict[str, Any]
    rows: list[Row]
    lines: list[section_cost.Line]

    @property
    def total(self) -> float:
        return section_cost.total(self.lines)


def of(repo_root: Path, part: object) -> str:
    """The package this part's table is counted into on this object; empty when none."""
    if getattr(part, "object", ""):
        return ""  # an object of the plot: its purchase list, no package yet
    named = str(getattr(part, "package", "") or "")
    if named:
        return named
    said = str((getattr(part, "data", None) or {}).get("package") or "")
    return "" if not said or own_programs(repo_root, said) else said


def from_tables(repo_root: Path, part: object) -> str:
    """The package to make from tables after this part's table changed; empty when the
    object counts it by programs of its own, or the part has no package."""
    pkg = of(repo_root, part)
    return "" if not pkg or own_programs(repo_root, pkg) else pkg


def _sections(repo_root: Path, pkg: str) -> list[Section]:
    return [
        part
        for part in sections.parts(repo_root)
        if isinstance(part, Section) and of(repo_root, part) == pkg
    ]


def tables(repo_root: Path, pkg: str) -> tuple[Path, ...]:
    """The tables the package is counted from."""
    return tuple(part.table for part in _sections(repo_root, pkg))


def parts(repo_root: Path, pkg: str) -> list[Part]:
    """The sections of the package that hold anything, counted as they are now."""
    out = []
    for section in _sections(repo_root, pkg):
        path = repo_root / section.table
        rows = section_files.parse_csv(path.read_text(encoding="utf-8")) if path.is_file() else []
        if not rows:
            continue
        plan = base_plan.load(repo_root)
        out.append(Part(section, plan, rows, section_cost.lines(repo_root, section, plan, rows)))
    return out


def money(found: list[Part]) -> float:
    return round(sum(part.total for part in found), 2)


def _notes(repo_root: Path, pkg: str) -> dict[str, Any]:
    path = repo_root / NOTES
    if not path.is_file():
        return {}
    return dict(json.loads(path.read_text(encoding="utf-8")).get(pkg) or {})


def bom_xlsx(found: list[Part]) -> bytes:
    """The list of materials in the layout every package keeps: literal quantity and price,
    the sum as a live formula, one total."""
    book = Workbook()
    book.remove(book.worksheets[0])
    sheet = book.create_sheet("Ведомость")
    sheet.append(HEAD)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="F0EEE9")
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    row = 1
    for part in found:
        code = part.section.standard.code
        asked = [line for line in part.lines if line.quantity]  # a row of nothing is not bought
        for n, line in enumerate(asked, start=1):
            row += 1
            note = part.section.name
            price = line.price or 0.0
            if line.later:  # named and never summed: the price is said in words
                note += f". Покупается позже, в сумму не входит; цена {price:g} USD"
                price = 0.0
            elif line.price is None:
                note += ". Цена не названа"
            sheet.append(
                (
                    f"{code}-{n:03d}",
                    line.name,
                    "",
                    1,
                    line.unit,
                    round(line.quantity, 2),
                    price,
                    f"=F{row}*G{row}",
                    note,
                    line.lot,
                )
            )
    sheet.append(("", "ИТОГО", "", "", "", "", "", f"=SUM(H2:H{max(row, 2)})", "", ""))
    sheet.cell(sheet.max_row, 2).font = Font(bold=True)
    sheet.cell(sheet.max_row, 8).font = Font(bold=True)
    for letter, width in zip("ABCDEFGHIJ", (12, 46, 14, 10, 8, 12, 14, 12, 44, 22), strict=True):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A2"
    words = book.create_sheet("Пояснения")
    for text in (
        ASSUMED,
        "Количество считает портал по таблицам точек разделов и плану дома.",
        "Сумма строки — формула «количество × цена»: поправьте цену, итог пересчитается.",
    ):
        words.append((text,))
    words.column_dimensions["A"].width = 110
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _e(text: object) -> str:
    return html.escape(str(text))


def _usd(value: float) -> str:
    return f"{value:,.2f}".replace(",", " ").replace(".", ",")


def _pdf(title: str, sub: str, body: str) -> bytes:
    page = (
        f"<html><head><meta charset='utf-8'><style>{CSS}</style></head><body>"
        f"<h1>{_e(title)}</h1><p class='sub'>{_e(sub)}</p>{body}</body></html>"
    )
    return bytes(HTML(string=page).write_pdf())


def _by_device(part: Part) -> list[tuple[str, int]]:
    catalog = part.section.catalog()
    count: dict[str, int] = {}
    for row in part.rows:
        name = str(catalog.get(row.key, {}).get("name") or row.key)
        count[name] = count.get(name, 0) + 1
    return sorted(count.items())


def task_pdf(pkg: str, obj: str, found: list[Part], notes: dict[str, Any]) -> bytes:
    """What is asked of the contractor and what to price: the task and the request."""
    body = ""
    for part in found:
        rooms = sorted({row.room for row in part.rows})
        body += f"<h2>{_e(part.section.name)}</h2>"
        body += (
            f"<p>{_e(sections.plural(len(part.rows), *part.section.words))} "
            f"в помещениях: {_e(', '.join(rooms))}.</p>"
        )
        body += "<table><tr><th>Что ставится</th><th class='n'>Сколько</th></tr>"
        body += "".join(
            f"<tr><td>{_e(name)}</td><td class='n'>{n}</td></tr>" for name, n in _by_device(part)
        )
        body += "</table>"
        unpriced = [line.name for line in part.lines if line.price is None]
        body += f"<p>Материалы раздела по оценочным ценам: {_usd(part.total)} USD."
        if unpriced:
            body += f" Без цены: {_e('; '.join(unpriced))}."
        body += "</p>"
    signs = str(notes.get("signs") or "")
    if signs:  # the node the portal never certifies stands before the request, not after it
        body += f"<h2>Что подписывает инженер</h2><p>{_e(signs)}</p>"
    body += "<h2>Что прислать в ответ</h2><ul>"
    body += "<li>Цену материалов по ведомости (файл 04) и цену работы отдельной строкой.</li>"
    body += "<li>Срок работ и что нужно от заказчика к началу.</li>"
    body += "<li>Замечания к листам (файл 02) и привязкам (файл 03): что не сходится.</li></ul>"
    body += f"<h2>Итого материалы пакета</h2><p>{_usd(money(found))} USD. {_e(ASSUMED)}</p>"
    title = f"Задание и запрос цены · {PACKAGE_NAMES.get(pkg, pkg)}"
    return _pdf(title, f"{obj} · по таблицам разделов и плану дома", body)


def bindings_pdf(pkg: str, obj: str, found: list[Part]) -> bytes:
    """Where every point stands: the rows of the tables, room by room."""
    body = ""
    for part in found:
        catalog, lines = part.section.catalog(), part.section.lines()
        body += f"<h2>{_e(part.section.name)}</h2><table><tr><th>№</th><th>Что</th>"
        body += "<th>Помещение</th><th>Место</th><th class='n'>Вдоль, мм</th>"
        body += "<th class='n'>Поперёк, мм</th><th class='n'>Высота, мм</th><th>Линия</th>"
        body += "<th>Примечание</th></tr>"
        for row in sorted(part.rows, key=lambda r: (r.room, r.number)):
            name = str(catalog.get(row.key, {}).get("name") or row.key)
            body += (
                f"<tr><td>{part.section.standard.code}_{row.number:03d}</td><td>{_e(name)}</td>"
                f"<td>{_e(row.room)}</td><td>{_e(row.place)}</td><td class='n'>{row.along}</td>"
                f"<td class='n'>{row.across or ''}</td><td class='n'>{row.height}</td>"
                f"<td>{_e(lines.get(row.line, row.line))}</td><td>{_e(row.note)}</td></tr>"
            )
        body += "</table>"
    body += (
        "<p class='sub'>«Вдоль» — от западного (северного) угла помещения вдоль стены, "
        "высота — от чистого пола до низа прибора.</p>"
    )
    title = f"Привязки · {PACKAGE_NAMES.get(pkg, pkg)}"
    return _pdf(title, f"{obj} · по таблицам точек разделов", body)


def drawings_pdf(found: list[Part]) -> bytes:
    """The sections' own sheets, one after another."""
    writer = PdfWriter()
    for part in found:
        for page in PdfReader(io.BytesIO(part.section.sheets(part.plan, part.rows))).pages:
            writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def build(repo_root: Path, pkg: str, obj: str) -> list[Part]:
    """Write the package's four documents, unstamped, from the tables as they are now.

    Returns the sections that went into it; nothing is written when no table holds a row.
    """
    found = parts(repo_root, pkg)
    if not found:
        return []
    folder = repo_root / "03_DELIVERABLES" / pkg
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "01_TZ_and_RFQ.pdf").write_bytes(task_pdf(pkg, obj, found, _notes(repo_root, pkg)))
    (folder / "02_Drawings.pdf").write_bytes(drawings_pdf(found))
    (folder / "03_Schematics_Bindings.pdf").write_bytes(bindings_pdf(pkg, obj, found))
    (folder / "04_BOM_Spec.xlsx").write_bytes(bom_xlsx(found))
    return found


def _version(repo_root: Path, pkg: str, bump: bool) -> str:
    """The draft version to stamp: the first, or the one after the package's latest."""
    path = repo_root / "03_DELIVERABLES" / pkg / "package_meta.json"
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "v1.0"
    version = str(meta.get("draft_version") or meta.get("current_version") or "")
    found = re.fullmatch(r"v(\d+)\.(\d+)", version)
    if not found:
        return "v1.0"
    return f"v{found.group(1)}.{int(found.group(2)) + 1}" if bump else version


def rebuild(repo_root: Path, status_base_url: str, only: str = "", bump: bool = True) -> list[str]:
    """Make anew, as drafts, the packages this object counts from tables, then its budget.

    `only` names one package; a package the object counts by programs of its own, or one no
    table holds a row for, is left alone. Returns what was made: `PKG (version)`.
    """
    from karkas_ai.services.deliverables_service import build_package_pdfs
    from scripts.build_master_budget import _object, build_master_budget

    name, code = _object(repo_root)
    obj = f"{name} ({code})" if code else name
    made = []
    for pkg in [only] if only else list(PACKAGE_NAMES):
        if own_programs(repo_root, pkg) or not build(repo_root, pkg, obj):
            continue
        version = _version(repo_root, pkg, bump)
        build_package_pdfs(
            deliverables_dir=repo_root / "03_DELIVERABLES",
            archive_dir=repo_root / "99_ARCHIVE",
            master_context_dir=repo_root / "00_MASTER_CONTEXT",
            status_base_url=status_base_url,
            pkg=pkg,
            version=version,
            approved=False,
        )
        made.append(f"{pkg} ({version})")
    if made:
        build_master_budget(repo_root)
    return made
