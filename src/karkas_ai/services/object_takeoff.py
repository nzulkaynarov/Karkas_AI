"""An object detailed in a file of its own: its quantities and its plan, from its bodies.

The author of an object of the plot (a sauna, a summer kitchen) details it in their own
editor and gives an IFC. `scripts/object_takeoff_worker.py` measures every body of it in the
CAD runtime Python; here the measures become what the next person needs: a table of
quantities by groups and by materials (`.xlsx`) and a sheet with the plan cut 1200 mm above
the floor, the floors with their areas and the overall sizes (`.pdf`). Nothing is typed in:
a new file gives new numbers. Heights are named from the clean floor of the old house, which
stands at z = 500 mm in every file.
"""

from __future__ import annotations

import io
import json
import subprocess
from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from karkas_ai.services import object_plan, section_files
from karkas_ai.services.site_freshness import sha256_file

WORKER = Path(__file__).resolve().parents[3] / "scripts" / "object_takeoff_worker.py"
OUT = Path("02_WORK_IN_PROGRESS/package_standard")
HOUSE_FLOOR_MM = 500
RECORD = "takeoff.json"
#: What an element is, in a person's words.
TYPES = {
    "IfcWall": "Стена", "IfcSlab": "Пол, настил, плита", "IfcRoof": "Кровля",
    "IfcCovering": "Отделка", "IfcDoor": "Дверь", "IfcWindow": "Окно",
    "IfcFooting": "Фундамент", "IfcBeam": "Балка", "IfcColumn": "Стойка",
    "IfcStair": "Лестница", "IfcRailing": "Ограждение", "IfcFurniture": "Мебель",
    "IfcSanitaryTerminal": "Сантехника", "IfcChimney": "Дымоход",
}  # fmt: skip
_FLAT = ("IfcSlab", "IfcRoof")
_STANDING = ("IfcWall", "IfcWindow", "IfcDoor")
_SOLID = ("IfcFooting", "IfcBeam", "IfcColumn", "IfcStair", "IfcChimney")
#: Groups that are the setting of the object, not the object: drawn, never counted.
AROUND = ("Вокруг",)


class TakeoffError(RuntimeError):
    """The object's file could not be measured; the message says why."""


def measure(repo_root: Path, ifc: Path, cad_python: Path, timeout_s: int = 300) -> dict[str, Any]:
    """Every body of the file, measured by the worker; the file's hash goes with the result."""
    if not ifc.is_file():
        raise TakeoffError(f"Файла «{ifc.name}» нет.")
    out = repo_root / OUT / ".takeoff.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    done = subprocess.run(
        [str(cad_python), "-I", str(WORKER), str(ifc), str(out)],
        capture_output=True, text=True, timeout=timeout_s, check=False,
    )  # fmt: skip
    if done.returncode != 0 or not out.is_file():
        tail = (done.stderr or done.stdout).strip().splitlines()[-1:] or ["нет ответа"]
        raise TakeoffError(f"Файл «{ifc.name}» не читается: {tail[0]}")
    data: dict[str, Any] = json.loads(out.read_text(encoding="utf-8"))
    out.unlink()
    data["sources"] = {ifc.name: sha256_file(ifc)}
    return data


def quantity(e: dict[str, Any]) -> tuple[float, str, str]:
    """What the element is ordered by: a number, its unit and how it was measured."""
    kind, up, side = str(e["type"]), float(e["up_m2"]), float(e["side_m2"]) / 2
    if kind in _FLAT or (kind == "IfcCovering" and up >= side):
        return round(up, 2), "м²", "сверху"
    if kind in _STANDING or kind == "IfcCovering":
        return round(side, 2), "м²", "одна сторона"
    if kind in _SOLID and e["closed"]:
        return round(float(e["volume_m3"]), 3), "м³", "объём"
    return 1.0, "шт", "комплект"


def counted(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The elements of the object itself, in the order of the file's groups."""
    order = {name: n for n, name in enumerate(data["groups"])}
    own = [e for e in data["elements"] if e["group"] not in AROUND]
    return sorted(own, key=lambda e: (order.get(e["group"], len(order)), e["name"]))


def by_material(data: dict[str, Any]) -> list[tuple[str, str, float, int]]:
    """Material → unit, the sum of what is ordered by it, the number of elements."""
    sums: dict[tuple[str, str], tuple[float, int]] = {}
    for e in counted(data):
        n, unit, _ = quantity(e)
        key = (str(e["material"]) or "не назван", unit)
        was = sums.get(key, (0.0, 0))
        sums[key] = (was[0] + n, was[1] + 1)
    return [(m, u, round(n, 2), c) for (m, u), (n, c) in sorted(sums.items())]


def floor_level(data: dict[str, Any]) -> int:
    return int(data["cut_level"]) - 1200


def floors(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The floors the plan names: the slabs whose top is the floor the plan is cut above."""
    level = floor_level(data)
    return [
        e
        for e in data["elements"]
        if e["type"] == "IfcSlab" and abs(int(e["box"][5]) - level) <= 60 and e["at"]
    ]


def floor_area(data: dict[str, Any]) -> float:
    """The floors and decks of the object itself, m²: without the platforms around it."""
    return sum(float(e["up_m2"]) for e in floors(data) if e["group"] not in AROUND)


def sunk(data: dict[str, Any]) -> list[dict[str, Any]]:
    """What the object holds lower than its floor, the lowest first: the lining of a basin,
    the steps down into it, a cover on the water; and what climbs from below up to the floor,
    a ramp. Foundations are not shown on a plan."""
    level = floor_level(data)

    def climbs(e: dict[str, Any]) -> bool:
        lies = e["type"] == "IfcCovering" and float(e["up_m2"]) >= float(e["side_m2"]) / 2
        return lies and int(e["box"][2]) <= level - 200 and int(e["box"][5]) <= level + 50

    low = [
        e
        for e in counted(data)
        if (int(e["box"][5]) <= level - 50 or climbs(e))
        and e["type"] != "IfcFooting"
        and e["group"] != "Фундамент"
        and e["shadow"]
    ]
    return sorted(low, key=lambda e: int(e["box"][5]))


def from_above(data: dict[str, Any]) -> bool:
    """Whether the object has neither a floor nor anything the plan would cut: it is then
    drawn as it is seen from above."""
    return not floors(data) and not any(e["cut"] for e in counted(data))


def _size(e: dict[str, Any]) -> str:
    x0, y0, z0, x1, y1, z1 = e["box"]
    return f"{x1 - x0} × {y1 - y0} × {z1 - z0}"


def table_xlsx(data: dict[str, Any], title: str) -> bytes:
    """The quantities for a person: every element by groups, then the sums by materials."""
    book = Workbook()
    fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    bold = Font(name="DejaVu Sans", size=10, bold=True, color="FFFFFF")

    def head(sheet: Any, names: Iterable[str]) -> None:
        sheet.append(list(names))
        for cell in sheet[1]:
            cell.fill, cell.font = fill, bold
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        sheet.freeze_panes = "A2"

    ws = book.worksheets[0]
    ws.title = "Объёмы"
    head(
        ws,
        (
            "Группа", "Предмет", "Что это", "Материал", "Габарит, мм (В–З × С–Ю × высота)",
            "Низ, мм от пола дома", "Площадь сверху, м²", "Площадь стороны, м²", "Объём, м³",
            "К заказу", "Ед.", "Как измерено",
        ),
    )  # fmt: skip
    for e in counted(data):
        n, unit, how = quantity(e)
        ws.append(
            [
                e["group"], e["name"], TYPES.get(e["type"], "Предмет"), e["material"], _size(e),
                int(e["box"][2]) - HOUSE_FLOOR_MM, e["up_m2"], round(float(e["side_m2"]) / 2, 2),
                e["volume_m3"] if e["closed"] else None, n, unit, how,
            ]
        )  # fmt: skip
    ws.auto_filter.ref = ws.dimensions

    wm = book.create_sheet("По материалам")
    head(wm, ("Материал", "Ед.", "Количество", "Предметов"))
    rows = by_material(data)
    for material, unit, n, count in rows:
        wm.append([material, unit, n, count])
    wm.append(["Всего предметов", "", "", f"=SUM(D2:D{len(rows) + 1})" if rows else 0])

    wn = book.create_sheet("Как читать")
    for line in (
        f"{title}: объёмы посчитаны по телам файла {', '.join(data['sources'])}.",
        "Площадь сверху — грани, которые смотрят вверх: у пола, настила и кровли это их площадь.",
        "Площадь стороны — половина стоящих граней: у стены и облицовки это одна сторона "
        "вместе с торцами и откосами, то есть до 10 % больше чистой площади.",
        "Объём не назван, если тело в файле не замкнуто.",
        "«К заказу» — мера, которой предмет обычно заказывают; остальные столбцы даны рядом.",
        "Предметы группы «Вокруг» (заборы, условные площадки) в таблицу не входят.",
        "Высоты названы от чистого пола старого дома.",
    ):
        wn.append([line])
    for sheet, widths in (
        (ws, (22, 46, 18, 30, 26, 12, 12, 12, 10, 10, 6, 16)),
        (wm, (40, 8, 12, 12)),
        (wn, (120,)),
    ):  # noqa: E501
        for i, width in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(i)].width = width
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _e(text: object) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _n(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


_CSS = (
    "@page{size:A3 landscape;margin:10mm}"
    "body{font-family:'DejaVu Sans',sans-serif;font-size:8pt;color:#1b1a17;margin:0}"
    "h1{font-size:13pt;margin:0 0 1mm}.sub{color:#6b6a66;font-size:7pt;margin:0 0 3mm}"
    ".row{display:flex;gap:6mm}.side{flex:1}"
    "table{border-collapse:collapse;width:100%;margin:0 0 3mm}"
    "th,td{border:.2mm solid #c9c6bd;padding:.8mm 1.2mm;text-align:left;vertical-align:top}"
    "th{background:#efede6;font-size:7pt}td.n{text-align:right;white-space:nowrap}"
    "h2{font-size:9pt;margin:2mm 0 1mm}"
)
_SCALES = (25, 40, 50, 75, 100, 150, 200)
_PAPER = (215.0, 245.0)  # the room the plan may take on the sheet, mm
WALL, GLASS, SOFT, FLOOR = "#3a3833", "#2a7f9e", "#8d8a82", "#f3eee2"
SUNK = "#dfeaf0"  # what lies lower than the floor: a basin, a pit, steps down


def _path(rings: list[list[list[float]]], at: Any) -> str:
    out = []
    for ring in rings:
        pts = [at(x, y) for x, y in ring]
        out.append("M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "Z")
    return "".join(out)


def plan_svg(data: dict[str, Any], plan: dict[str, Any] | None = None) -> tuple[str, int]:
    """The plan cut 1200 mm above the floor, north up, and the scale it is drawn in.

    With the `plan` of the object its rooms are numbered; without one, its floors are.
    """
    own = counted(data)
    level, cut = floor_level(data), int(data["cut_level"])
    named = floors(data)
    above = from_above(data)  # nothing stands at the cut: a podium, a pool, a platform
    below = sunk(data) if named else []  # a lower yard or steps may reach beyond the floor
    frame = own if above else [e for e in own if e["cut"] or e in named or e in below]
    if not frame:
        raise TakeoffError("В файле нет ни одного предмета объекта: план не из чего чертить.")
    x0 = min(e["box"][0] for e in frame) - 400
    y0 = min(e["box"][1] for e in frame) - 400
    x1 = max(e["box"][3] for e in frame) + 400
    y1 = max(e["box"][4] for e in frame) + 400
    scale = next(
        (s for s in _SCALES if (x1 - x0) / s <= _PAPER[0] - 24 and (y1 - y0) / s <= _PAPER[1] - 16),
        _SCALES[-1],
    )
    k, pad_x, pad_y = 1 / scale, 16.0, 6.0
    wide, high = (x1 - x0) * k + pad_x + 8, (y1 - y0) * k + pad_y + 10

    def at(x: float, y: float) -> tuple[float, float]:
        return pad_x + (x - x0) * k, pad_y + (y1 - y) * k

    body = []
    for e in named:
        body.append(
            f'<path d="{_path(e["shadow"], at)}" fill="{FLOOR}" '
            f'stroke="{SOFT}" stroke-width=".15"/>'
        )
    for fill in (SUNK, "none"):  # under the floor: one tone, then every outline over it
        for e in below:
            body.append(
                f'<path d="{_path(e["shadow"], at)}" fill="{fill}" '
                f'stroke="{SOFT}" stroke-width=".18"/>'
            )
    for e in data["elements"]:  # low things under the cut: furniture, fixtures, the setting
        low = e["box"][5] <= cut and e["box"][5] > level + 50 and e["box"][2] < cut
        flat = e["type"] in ("IfcSlab", "IfcCovering", "IfcFooting", "IfcBeam")
        if above or (low and not flat):
            body.append(
                f'<path d="{_path(e["shadow"], at)}" fill="none" '
                f'stroke="{SOFT}" stroke-width=".18"/>'
            )  # noqa: E501
    for e in data["elements"]:
        if not e["cut"]:
            continue
        if e["type"] in ("IfcWall", "IfcColumn") or e["group"] in ("Стены", "Перегородки"):
            style = f'fill="{WALL}" stroke="{WALL}" stroke-width=".1"'
        elif e["type"] in ("IfcWindow", "IfcDoor"):
            style = f'fill="#d9ecf3" stroke="{GLASS}" stroke-width=".25"'
        else:
            style = f'fill="none" stroke="{SOFT}" stroke-width=".25"'
        body.append(f'<path d="{_path(e["cut"], at)}" {style}/>')
    marks = [(e["at"], n) for n, e in enumerate(named, 1)]
    if plan:
        marks = [(room["label"], room["number"]) for room in plan["rooms"]]
    for place, n in marks:
        x, y = at(*place)
        body.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2.3" fill="#fff" stroke="{WALL}" stroke-width=".25"/>'  # noqa: E501
            f'<text x="{x:.2f}" y="{y + 0.9:.2f}" font-size="2.6" text-anchor="middle" font-weight="700">{n}</text>'  # noqa: E501
        )
    # the overall sizes of what the plan cuts: along the bottom and the left side
    walls = [
        e for e in own if e["cut"] and (e["type"] == "IfcWall" or e["group"] == "Стены")
    ] or frame
    wx0, wy0 = min(e["box"][0] for e in walls), min(e["box"][1] for e in walls)
    wx1, wy1 = max(e["box"][3] for e in walls), max(e["box"][4] for e in walls)
    (ax, ay), (bx, _) = at(wx0, y0), at(wx1, y0)
    ay += 4
    body.append(
        f'<path d="M{ax:.2f} {ay:.2f}L{bx:.2f} {ay:.2f}M{ax:.2f} {ay - 1.5:.2f}v3M{bx:.2f} {ay - 1.5:.2f}v3" stroke="{WALL}" stroke-width=".2"/>'  # noqa: E501
        f'<text x="{(ax + bx) / 2:.2f}" y="{ay + 3.4:.2f}" font-size="2.8" text-anchor="middle">{wx1 - wx0}</text>'  # noqa: E501
    )
    (cx, cy), (_, dy) = at(x0, wy1), at(x0, wy0)
    cx -= 4
    body.append(
        f'<path d="M{cx:.2f} {cy:.2f}L{cx:.2f} {dy:.2f}M{cx - 1.5:.2f} {cy:.2f}h3M{cx - 1.5:.2f} {dy:.2f}h3" stroke="{WALL}" stroke-width=".2"/>'  # noqa: E501
        f'<text x="{cx - 1.2:.2f}" y="{(cy + dy) / 2:.2f}" font-size="2.8" text-anchor="middle" transform="rotate(-90 {cx - 1.2:.2f} {(cy + dy) / 2:.2f})">{wy1 - wy0}</text>'  # noqa: E501
    )
    nx, ny = wide - 6, 9.0
    body.append(
        f'<path d="M{nx:.2f} {ny + 5:.2f}L{nx:.2f} {ny - 4:.2f}M{nx - 1.6:.2f} {ny - 1:.2f}L{nx:.2f} {ny - 4:.2f}L{nx + 1.6:.2f} {ny - 1:.2f}" fill="none" stroke="{WALL}" stroke-width=".3"/>'  # noqa: E501
        f'<text x="{nx:.2f}" y="{ny - 5:.2f}" font-size="2.8" text-anchor="middle">С</text>'
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{wide:.1f}mm" height="{high:.1f}mm" '
        f'viewBox="0 0 {wide:.2f} {high:.2f}" font-family="DejaVu Sans">{"".join(body)}</svg>'
    )
    return svg, scale


def _table(head: list[str], rows: Sequence[Sequence[object]], numbers: set[int]) -> str:
    cells = "".join(f"<th>{_e(h)}</th>" for h in head)
    body = "".join(
        "<tr>"
        + "".join(
            f'<td class="n">{_e(c)}</td>' if i in numbers else f"<td>{_e(c)}</td>"
            for i, c in enumerate(row)
        )
        + "</tr>"
        for row in rows
    )
    return f"<table><tr>{cells}</tr>{body}</table>"


def _floor_words(data: dict[str, Any]) -> str:
    off = floor_level(data) - HOUSE_FLOOR_MM
    if not off:
        return "пол объекта вровень с чистым полом старого дома"
    return f"пол объекта на {abs(off)} мм {'выше' if off > 0 else 'ниже'} чистого пола старого дома"


def sheet_html(data: dict[str, Any], title: str, plan: dict[str, Any] | None = None) -> str:
    svg, scale = plan_svg(data, plan)
    named = floors(data)
    rooms = [[n, e["name"], e["material"], _n(float(e["up_m2"]))] for n, e in enumerate(named, 1)]
    inside = floor_area(data)
    groups: dict[str, int] = {}
    for e in counted(data):
        groups[e["group"]] = groups.get(e["group"], 0) + 1
    materials = [
        [m, f"{_n(n, 2 if u == 'м³' else 1)} {u}"]
        for m, u, n, _ in sorted(by_material(data), key=lambda r: -r[2])
        if u != "шт"
    ][:16]
    source = ", ".join(data["sources"])
    mark = next(iter(data["sources"].values()))[:8]
    if from_above(data):
        what, legend, floor_part = "вид сверху", "контуры предметов, как они видны сверху", ""
    else:
        what = "план на высоте 1200 мм от пола"
        legend = (
            f"{_floor_words(data)} · тёмное — стены в разрезе, голубое — окна и двери, "
            "тонкое серое — то, что ниже разреза"
            + (", светло-синее — то, что ниже пола" if sunk(data) else "")
        )
        floor_part = (
            "<h2>Полы и настилы на плане</h2>"
            + _table(["№", "Что", "Материал", "Площадь, м²"], rooms, {0, 3})
            + f"<p>Полы и настилы объекта без площадок вокруг него: {_n(inside)} м².</p>"
        )
        if plan:  # the rooms carry the numbers; the floors are listed without them
            floor_part = (
                "<h2>Помещения на плане</h2>"
                + _table(
                    ["№", "Помещение", "В чистоте, мм (В–З × С–Ю)", "Площадь, м²", "Высота, мм"],
                    object_plan.rooms_table(plan),
                    {0, 2, 3, 4},
                )
                + "<h2>Полы и настилы</h2>"
                + _table(["Что", "Материал", "Площадь, м²"], [r[1:] for r in rooms], {2})
                + f"<p>Полы и настилы объекта без площадок вокруг него: {_n(inside)} м².</p>"
            )
    return (
        f'<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><style>{_CSS}</style></head>'
        f"<body><h1>{_e(title)}: {what}, 1:{scale}</h1>"
        f'<p class="sub">Сделано из файла автора «{_e(source)}» ({mark}) · '
        f"{datetime.now():%d.%m.%Y %H:%M} · север вверху · {legend}"
        f'</p><div class="row"><div>{svg}</div><div class="side">'
        + floor_part
        + '<div class="row"><div class="side"><h2>Из чего состоит</h2>'
        + _table(["Группа", "Предметов"], [[g, c] for g, c in groups.items()], {1})
        + '</div><div class="side"><h2>Главные материалы</h2>'
        + _table(["Материал", "К заказу"], materials, {1})
        + "</div></div>"
        + "<p>Полная таблица по каждому предмету — в файле объёмов. Несущие конструкции, "
        "печи с дымоходами, газ и электрику проверяет инженер.</p>"
        "</div></div></body></html>"
    )


def sheet_pdf(data: dict[str, Any], title: str, plan: dict[str, Any] | None = None) -> bytes:
    from weasyprint import HTML

    return bytes(HTML(string=sheet_html(data, title, plan)).write_pdf())


def issue(repo_root: Path, ifc: Path, cad_python: Path, name: str = "") -> dict[str, Any]:
    """Measure the object's file and write its quantities and its sheet beside it.

    The files go to `package_standard/<name>/`; `takeoff.json` there keeps the measures and
    the hash of the file they were made from.
    """
    name = name or ifc.stem
    data = measure(repo_root, ifc, cad_python)
    folder = repo_root / OUT / name
    files = write(data, folder, name, repo_root)
    return {"folder": folder, "files": files, "elements": len(counted(data)), "data": data}


def write(
    data: dict[str, Any], folder: Path, name: str, repo_root: Path | None = None
) -> list[str]:
    """The table of quantities, the sheet and the measures themselves, into a folder.

    An object with rooms also gives its plan as a drawing, for a section to be drawn over;
    the rooms take their names from the table of `repo_root`, where one is given.
    """
    title = name.replace("_", " ")
    folder.mkdir(parents=True, exist_ok=True)
    plan = object_plan.of(data, title, repo_root)
    files = {
        f"{name}_объёмы.xlsx": table_xlsx(data, title),
        f"{name}_план.pdf": sheet_pdf(data, title, plan),
    }
    if plan:
        drawing = section_files.dxf_text(section_files.plan_dxf(plan))
        files[f"{name}_план.dxf"] = drawing.encode("utf-8")
    for file, content in files.items():
        (folder / file).write_bytes(content)
    (folder / RECORD).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return sorted(files)
