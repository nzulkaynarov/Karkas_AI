"""A section's files by the package standard: the table of points and the drawing over the base.

The data of a point lives in the table; the drawing carries the point's number. On the
drawing every point is a block of its own whose name starts with the number (`ЭО_017 Розетка
двойная - Кухня`; a program reads the number alone): the one thing every program keeps, where
text and block attributes are lost on the way (SketchUp drops text and dimensions of a DXF,
FreeCAD drops attributes). Inside it sit the device's sign (a shared block, `ЭО_Розетка`) and
the number drawn as outlines, so it shows where text does not.

Frame of every file: millimetres, x east, y north, zero where the base has it.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, fields, replace
from typing import Any

import ezdxf
from ezdxf import path as dxf_path
from ezdxf.addons import text2path
from ezdxf.document import Drawing
from ezdxf.enums import TextEntityAlignment
from ezdxf.filemanagement import new as new_drawing
from ezdxf.fonts.font_face import FontFace
from ezdxf.layouts.blocklayout import BlockLayout
from ezdxf.layouts.layout import Modelspace
from ezdxf.math import Matrix44
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation

from karkas_ai.services import object_plan

CEILING = "потолок"
FLOOR = "пол"
#: Places tied by two distances, from the west and from the north wall of the room.
FLAT = (CEILING, FLOOR)
OUTSIDE = "Снаружи"
SIDES = ("север", "юг", "запад", "восток", CEILING, FLOOR)

#: Column of the table → field of a row. The order is the table's.
COLUMNS: tuple[tuple[str, str], ...] = (
    ("номер", "number"),
    ("помещение", "room"),
    ("прибор", "key"),
    ("где", "place"),
    ("вдоль", "along"),
    ("поперёк", "across"),
    ("высота", "height"),
    ("линия", "line"),
    ("клавиша", "control"),
    ("длина", "length"),
    ("поворот", "turn"),
    ("x", "x"),
    ("y", "y"),
    ("примечание", "note"),
)

#: Kind of a device in the catalog → (layer, the shared block of its sign).
SIGNS: dict[str, tuple[str, str]] = {
    "socket": ("Розетки", "Розетка"),
    "socket_wet": ("Розетки", "Розетка_влагозащищённая"),
    "outlet": ("Розетки", "Вывод_кабеля"),
    "switch": ("Выключатели", "Выключатель"),
    "light": ("Свет", "Светильник"),
    "sensor": ("Свет", "Датчик"),
    "panel": ("Щиты", "Щит"),
    "cabinet": ("Щиты", "Щит"),
}
LOW_CURRENT = "low"
BASE_LAYERS = (("АР_Стены", 7), ("АР_Проёмы", 5), ("АР_Помещения", 8))
SECTION_LAYERS = (
    ("Розетки", 1),
    ("Выключатели", 3),
    ("Свет", 30),
    ("Слаботочка", 6),
    ("Щиты", 4),
)
FONT = FontFace(family="DejaVu Sans")
NUMBER_MM = 110  # height of a point's number on the plan
ROOM_MM = 180  # height of a room's name


class SectionFileError(ValueError):
    """The file does not follow the standard; the text is for the person who handed it in."""


@dataclass(frozen=True)
class Row:
    """A point as the table holds it."""

    number: int
    room: str
    key: str  # the device by the catalog
    place: str  # the room's wall (север, юг, запад, восток) or «потолок»
    along: int = 0  # mm from the room's west (north) corner along the wall
    across: int = 0  # on the ceiling: mm from the room's north wall
    height: int = 0  # mm from the clean floor to the bottom of the device
    line: str = ""  # the panel's line
    control: str = ""  # a light: the key that turns it on
    length: int = 0  # a track or a strip: mm
    turn: int = 0  # on the ceiling: 0 runs west to east, 90 north to south
    x: int = 0  # mm in the base's frame
    y: int = 0
    note: str = ""


_INT_FIELDS = {f.name for f in fields(Row) if f.type == "int"}


def rows_csv(rows: list[Row]) -> str:
    """The table as text: `;` between cells, one point a line, by number."""
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\n")
    w.writerow([c for c, _ in COLUMNS])
    for r in sorted(rows, key=lambda r: r.number):
        d = asdict(r)
        w.writerow([d[f] for _, f in COLUMNS])
    return out.getvalue()


def parse_csv(text: str, new_points: bool = False) -> list[Row]:
    """The table back from text. A row that cannot be read is named by its line. A returned
    table may hold `new_points`: rows without a number (0)."""
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";")
    head = next(reader, None)
    if head is None or [h.strip().lower() for h in head] != [c for c, _ in COLUMNS]:
        raise SectionFileError(
            "Первая строка таблицы точек должна быть: " + ";".join(c for c, _ in COLUMNS)
        )
    rows: list[Row] = []
    seen: dict[int, int] = {}
    for n, cells in enumerate(reader, start=2):
        if not any(c.strip() for c in cells):
            continue
        if len(cells) != len(COLUMNS):
            raise SectionFileError(f"Строка {n}: ячеек {len(cells)}, а нужно {len(COLUMNS)}.")
        values: dict[str, Any] = {}
        for (column, field), cell in zip(COLUMNS, cells, strict=True):
            cell = cell.strip()
            if field in _INT_FIELDS:
                try:
                    values[field] = int(float(cell.replace(",", "."))) if cell else 0
                except ValueError:
                    raise SectionFileError(
                        f"Строка {n}, «{column}»: нужно число в миллиметрах, а стоит «{cell}»."
                    ) from None
            else:
                values[field] = cell
        row = Row(**values)
        if row.number < 0 or (row.number == 0 and not new_points):
            raise SectionFileError(f"Строка {n}: у точки нет номера.")
        if row.number and row.number in seen:
            raise SectionFileError(
                f"Строка {n}: номер {row.number} уже стоит в строке {seen[row.number]}."
            )
        if row.place not in SIDES:
            raise SectionFileError(
                f"Строка {n}, «где»: «{row.place}». Бывает: " + ", ".join(SIDES) + "."
            )
        seen[row.number] = n
        rows.append(row)
    return rows


#: A device this close to a door or a window belongs to it (a switch by the door), mm.
BESIDE = 400


def reseat(
    rows: list[Row], before: dict[str, Any], plan: dict[str, Any]
) -> tuple[list[Row], list[str]]:
    """The points put on the walls of the plan as it stands now, and what is off.

    A point on a wall keeps its distance from the room's corner; one beside a door or a
    window that moved goes with it, so a switch stays by its door. A point on the ceiling
    keeps its share of the room, so a lamp in the middle stays in the middle. A point that
    lands in an opening or past its wall is named for the section's lead. The same plan
    before and after changes nothing.
    """
    was = {str(r["name"]): r["rect"] for r in before.get("rooms", [])}
    now = {str(r["name"]): r["rect"] for r in plan.get("rooms", [])}
    out: list[Row] = []
    off: list[str] = []
    for r in rows:
        if r.room not in was or r.room not in now:
            out.append(r)
            continue
        ox0, oy0, ox1, oy1 = was[r.room]
        x0, y0, x1, y1 = now[r.room]
        along, across = float(r.along), float(r.across)
        if r.place in FLAT:
            along *= (x1 - x0) / (ox1 - ox0)
            across *= (y1 - y0) / (oy1 - oy0)
        else:
            shift = _opening_shift(before, plan, r)
            if shift and r.place in ("север", "юг"):
                along += ox0 + shift - x0
            elif shift:  # along an east or a west wall the distance runs from the north corner
                along += y1 - oy1 - shift
        x, y = {
            "север": (x0 + along, y1),
            "юг": (x0 + along, y0),
            "запад": (x0, y1 - along),
            "восток": (x1, y1 - along),
            CEILING: (x0 + along, y1 - across),
            FLOOR: (x0 + along, y1 - across),
        }[r.place]
        moved = replace(r, along=round(along), across=round(across), x=round(x), y=round(y))
        out.append(moved)
        name = f"№ {r.number}, {r.room}, {r.place}"
        half = r.length / 2 if r.place in FLAT else 0.0
        hx, hy = (0.0, half) if r.turn == 90 else (half, 0.0)
        if not (x0 <= x - hx and x + hx <= x1 and y0 <= y - hy and y + hy <= y1):
            off.append(f"{name}: выходит за край помещения")
        elif r.place not in FLAT:
            hit = opening_at(plan, moved)
            if hit:
                off.append(f"{name}: попадает в проём {hit}")
    return out, off


def _opening_shift(before: dict[str, Any], plan: dict[str, Any], row: Row) -> float:
    """How far the edge of the opening a point stands beside has moved along its wall, mm.

    The nearer edge counts: a door made wider to one side takes along only what stands there.
    """
    now = {o["name"]: o["rect"] for w in plan.get("walls", []) for o in w["openings"]}
    near: list[tuple[float, float]] = []
    for wall in before.get("walls", []):
        x0, y0, x1, y1 = wall["rect"]
        if not (x0 - 2 <= row.x <= x1 + 2 and y0 - 2 <= row.y <= y1 + 2):
            continue
        k = 0 if wall["axis"] == "x" else 1
        if (k == 0) != (row.place in ("север", "юг")):
            continue
        at = (row.x, row.y)[k]
        for o in wall["openings"]:
            gap = max(o["rect"][k] - at, at - o["rect"][k + 2], 0)
            if o["name"] in now and gap <= BESIDE:
                edge = k if at < (o["rect"][k] + o["rect"][k + 2]) / 2 else k + 2
                near.append((gap, now[o["name"]][edge] - o["rect"][edge]))
    return min(near)[1] if near else 0.0


def opening_at(plan: dict[str, Any], row: Row) -> str:
    """The opening of the wall a point sits in, by place and height; empty when none."""
    for wall in plan.get("walls", []):
        for o in wall["openings"]:
            x0, y0, x1, y1 = o["rect"]
            inside = x0 - 1 <= row.x <= x1 + 1 and y0 - 1 <= row.y <= y1 + 1
            if inside and o["sill"] <= row.height < o["sill"] + o["height"]:
                return str(o["name"])
    return ""


def block_name(section: str, number: int, what: str = "") -> str:
    """The point's block: its number, then what it is, for the person who reads the list.

    A program knows the point by the number alone (`read_dxf`).
    """
    plain = re.sub(r"[^\w .×()\-]+", " ", what).strip()  # what a block's name may hold
    return f"{section}_{number:03d}" + (f" {re.sub(r' +', ' ', plain)}" if plain else "")


def _layer(standard: Standard, row: Row, kind: str) -> str:
    if standard.low and row.line == LOW_CURRENT:
        return standard.low
    return standard.signs.get(kind, standard.signs[standard.default])[0]


def _inward(row: Row) -> tuple[float, float]:
    """Unit vector from the wall into the room (out of the house for a point on a facade)."""
    v = {"север": (0.0, -1.0), "юг": (0.0, 1.0), "запад": (1.0, 0.0), "восток": (-1.0, 0.0)}.get(
        row.place, (0.0, -1.0)
    )
    return (-v[0], -v[1]) if row.room == OUTSIDE else v


def _turn_of(v: tuple[float, float]) -> float:
    """Degrees that bring a sign drawn towards +y to look along `v`."""
    return {(0.0, 1.0): 0.0, (0.0, -1.0): 180.0, (1.0, 0.0): -90.0, (-1.0, 0.0): 90.0}[v]


def _outlines(
    layout: Modelspace | BlockLayout, text: str, at: tuple[float, float], size: float, layer: str
) -> None:
    """Text as closed outlines: it shows in programs that drop the text of a DXF."""
    paths = text2path.make_paths_from_str(
        text, FONT, size=size, align=TextEntityAlignment.MIDDLE_CENTER
    )
    move = Matrix44.translate(at[0], at[1], 0)
    dxf_path.render_lwpolylines(
        layout,
        [p.transform(move) for p in paths],
        distance=size / 40,
        segments=4,
        dxfattribs={"layer": layer},
    )


def _signs(doc: Drawing, section: str) -> None:
    """The shared signs, drawn from the wall towards +y; everything on layer 0 (by block)."""

    def new(name: str) -> BlockLayout:
        return doc.blocks.new(f"{section}_{name}")

    b = new("Розетка")
    b.add_line((0, 0), (0, 60))
    b.add_arc((0, 150), 90, 180, 360)
    b.add_line((-90, 150), (90, 150))
    b = new("Розетка_влагозащищённая")
    b.add_line((0, 0), (0, 60))
    b.add_arc((0, 150), 90, 180, 360)
    b.add_line((-90, 150), (90, 150))
    b.add_arc((0, 150), 50, 180, 360)
    b = new("Вывод_кабеля")
    b.add_line((0, 0), (0, 60))
    b.add_lwpolyline([(-50, 60), (50, 60), (50, 160), (-50, 160)], close=True)
    b = new("Выключатель")
    b.add_circle((0, 60), 40)
    b.add_line((28, 88), (130, 190))
    b.add_line((130, 190), (165, 155))
    b = new("Светильник")
    b.add_circle((0, 0), 90)
    b.add_line((-64, -64), (64, 64))
    b.add_line((-64, 64), (64, -64))
    b = new("Датчик")
    b.add_circle((0, 0), 80)
    b.add_circle((0, 0), 30)
    b = new("Щит")
    b.add_lwpolyline([(-200, 0), (200, 0), (200, 120), (-200, 120)], close=True)
    b.add_line((-200, 0), (200, 120))


def _water_signs(doc: Drawing, section: str) -> None:
    """The signs of water, sewer and heating, drawn from the wall towards +y."""

    def new(name: str) -> BlockLayout:
        return doc.blocks.new(f"{section}_{name}")

    b = new("Прибор")  # a fixture: its axis and a bowl
    b.add_line((0, 0), (0, 80))
    b.add_lwpolyline([(-200, 80), (200, 80), (200, 380), (-200, 380)], close=True)
    b.add_circle((0, 230), 60)
    b = new("Вывод_воды")  # a single outlet: a tap, a machine
    b.add_line((0, 0), (0, 80))
    b.add_circle((0, 140), 60)
    b.add_line((-60, 140), (60, 140))
    b = new("Канализация")  # a drain or the pipe that leaves the house
    b.add_circle((0, 0), 110)
    b.add_circle((0, 0), 40)
    b = new("Отопление")  # a boiler, a tank
    b.add_line((0, 0), (0, 60))
    b.add_lwpolyline([(-220, 60), (220, 60), (220, 460), (-220, 460)], close=True)
    b.add_line((-220, 60), (220, 460))
    b.add_line((-220, 460), (220, 60))
    b = new("Коллектор")  # a manifold in its cabinet
    b.add_lwpolyline([(-300, 0), (300, 0), (300, 120), (-300, 120)], close=True)
    for x in (-200, -100, 0, 100, 200):
        b.add_line((x, 120), (x, 200))
    b = new("Ввод")  # where a pipe enters the house
    b.add_lwpolyline([(0, 0), (-90, 160), (90, 160)], close=True)


@dataclass(frozen=True)
class Standard:
    """What a section's files are made of: its letters, layers and signs."""

    code: str  # the letters before every block and file of the section
    #: Kind of a device in the catalog → (layer, the shared block of its sign without letters).
    signs: dict[str, tuple[str, str]]
    layers: tuple[tuple[str, int], ...]  # the section's layers with their colours
    draw: Callable[[Drawing, str], None]  # draws the shared signs into a drawing
    default: str  # the kind taken for a device the catalog does not name
    low: str = ""  # layer of the points on the low-current line, where the section has one
    line_title: str = "Линия щита"
    height_note: str = "Размеры в миллиметрах. Высота — от чистого пола до низа прибора."
    how: tuple[str, ...] = ()  # the section's own lines of «Как заполнять»


ELECTRICS = Standard(
    code="ЭО",
    signs={kind: (f"ЭО_{layer}", sign) for kind, (layer, sign) in SIGNS.items()},
    layers=tuple((f"ЭО_{name}", colour) for name, colour in SECTION_LAYERS),
    draw=_signs,
    default="outlet",
    low="ЭО_Слаботочка",
    how=(
        "Трек или лента: точка — их середина, «Длина» — вся длина, "
        "«Поворот» 0 — с запада на восток, 90 — с севера на юг.",
    ),
)
WATER = Standard(
    code="ВК",
    signs={
        "fixture": ("ВК_Вода", "Прибор"),
        "tap": ("ВК_Вода", "Вывод_воды"),
        "input": ("ВК_Вода", "Ввод"),
        "drain": ("ВК_Канализация", "Канализация"),
        "heater": ("ОВ_Отопление", "Отопление"),
        "radiator": ("ОВ_Отопление", "Отопление"),
        "manifold": ("ОВ_Отопление", "Коллектор"),
    },
    layers=(("ВК_Вода", 5), ("ВК_Канализация", 30), ("ОВ_Отопление", 1)),
    draw=_water_signs,
    default="fixture",
    line_title="Линия",
    height_note=(
        "Размеры в миллиметрах. «Вдоль стены» — до оси прибора. «Высота» — от чистого пола "
        "до выводов воды; пусто — высота по каталогу для этого прибора."
    ),
    how=(
        "Ванна, радиатор, полотенцесушитель: «Длина» — длина прибора вдоль стены.",
        "Модель прибора пишите в «Примечание»: по ней сантехник сверит высоты выводов.",
    ),
)


def _number_places(rows: list[Row]) -> dict[int, tuple[float, float]]:
    """Where each number stands relative to its point: stepped away where points crowd."""
    first, wide = 330.0, 260.0
    out: dict[int, tuple[float, float]] = {}
    taken: dict[tuple[str, str], list[tuple[float, int]]] = {}
    for r in sorted(rows, key=lambda r: (r.room, r.place, r.along, r.number)):
        if r.place in FLAT:
            out[r.number] = (0.0, -(NUMBER_MM + (60.0 if r.length else 110.0)))
            continue
        vx, vy = _inward(r)
        rows_used = taken.setdefault((r.room, r.place), [])
        level = 0
        while any(lv == level and abs(a - r.along) < wide for a, lv in rows_used):
            level += 1
        rows_used.append((float(r.along), level))
        # a number is wider than it is tall: side by side it needs a longer step
        step = NUMBER_MM * (2.6 if vx else 1.4)
        d = first + level * step
        out[r.number] = (vx * d, vy * d)
    return out


def _base_drawing(plan: dict[str, Any]) -> Drawing:
    """The plan of the house on its own layers: walls as cut, openings, rooms with areas."""
    doc = new_drawing("R2010", setup=True)
    doc.units = ezdxf.units.MM
    doc.header["$MEASUREMENT"] = 1
    for name, colour in BASE_LAYERS:
        doc.layers.add(name, color=colour)
    msp = doc.modelspace()
    for body in plan.get("wall_section", []):
        for ring in [body["outer"], *body["holes"]]:
            msp.add_lwpolyline(ring, close=True, dxfattribs={"layer": "АР_Стены"})
    for wall in plan.get("walls", []):
        for o in wall["openings"]:
            x0, y0, x1, y1 = o["rect"]
            box = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            msp.add_lwpolyline(box, close=True, dxfattribs={"layer": "АР_Проёмы"})
            if o["kind"] == "window":  # the glass: a line along the middle of the wall
                mid = (
                    ((x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2))
                    if wall["axis"] == "x"
                    else (((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1))
                )
                msp.add_line(*mid, dxfattribs={"layer": "АР_Проёмы"})
    for room in plan.get("rooms", []):
        x, y = room["label"]
        _outlines(msp, str(room["name"]), (x, y + ROOM_MM * 0.8), ROOM_MM, "АР_Помещения")
        area = f"{room['area_m2']:.2f}".replace(".", ",") + " м²"
        _outlines(msp, area, (x, y - ROOM_MM * 0.8), ROOM_MM * 0.7, "АР_Помещения")
    for text, x, y in object_plan.captions(plan):  # the storeys lie side by side: each is named
        _outlines(msp, text, (x, y + ROOM_MM * 4), ROOM_MM * 1.4, "АР_Помещения")
    return doc


def plan_dxf(plan: dict[str, Any]) -> Drawing:
    """The plan of the house alone, to draw a new part over; it names the base it is made of."""
    doc = _base_drawing(plan)
    sources = plan.get("sources") or {}
    house = str(sources.get("dream_home.ifc", ""))[:8]
    mark = house or str(next(iter(sources.values()), ""))[:8]  # an object: its author's file
    rects = [w["rect"] for w in plan.get("walls", [])]
    if mark and rects:
        doc.header.custom_vars.append("Основа", mark)
        middle = (min(r[0] for r in rects) + max(r[2] for r in rects)) / 2
        under = min(r[1] for r in rects) - ROOM_MM * 4
        said = (
            f"План дома, основа {mark}"
            if house
            else f"{plan.get('building', 'Объект')}, файл {mark}"
        )
        _outlines(doc.modelspace(), said, (middle, under), ROOM_MM, "АР_Помещения")
    return doc


def section_dxf(
    plan: dict[str, Any],
    rows: list[Row],
    catalog: dict[str, dict[str, Any]],
    standard: Standard | None = None,
) -> Drawing:
    """The section's drawing over the base's plan."""
    standard = standard or ELECTRICS
    section = standard.code
    doc = _base_drawing(plan)
    for name, colour in standard.layers:
        doc.layers.add(name, color=colour)
    msp = doc.modelspace()

    standard.draw(doc, section)
    places = _number_places(rows)
    for r in sorted(rows, key=lambda r: r.number):
        kind = str(catalog.get(r.key, {}).get("kind", standard.default))
        layer = _layer(standard, r, kind)
        what = f"{catalog.get(r.key, {}).get('name', r.key)} - {r.room}"
        block = doc.blocks.new(block_name(section, r.number, what))
        if r.length:  # a track or a strip: a line of its own length, the point is its middle
            along_y = r.turn == 90 if r.place in FLAT else r.place in ("запад", "восток")
            h = r.length / 2
            a, b = ((0, -h), (0, h)) if along_y else ((-h, 0), (h, 0))
            dashed = "strip" in r.key
            block.add_line(a, b, dxfattribs={"linetype": "DASHED" if dashed else "BYBLOCK"})
            tick = (40, 0) if along_y else (0, 40)
            for end in (a, b):
                block.add_line(
                    (end[0] - tick[0], end[1] - tick[1]), (end[0] + tick[0], end[1] + tick[1])
                )
        else:
            sign = f"{section}_{standard.signs.get(kind, standard.signs[standard.default])[1]}"
            turn = 0.0 if r.place in FLAT else _turn_of(_inward(r))
            block.add_blockref(sign, (0, 0), dxfattribs={"rotation": turn})
        _outlines(block, str(r.number), places[r.number], NUMBER_MM, "0")
        msp.add_blockref(block.name, (r.x, r.y), dxfattribs={"layer": layer})
    return doc


def dxf_text(doc: Drawing) -> str:
    out = io.StringIO()
    doc.write(out)
    return out.getvalue()


@dataclass(frozen=True)
class Drawn:
    """What a returned drawing says about its points."""

    #: number → (x, y) of the point, mm
    points: dict[int, tuple[int, int]]
    #: a number that stands more than once: every place it stands at
    repeated: dict[int, list[tuple[int, int]]]
    #: a bare sign with no number: a point somebody added (sign's name, x, y)
    added: list[tuple[str, int, int]]


def read_dxf(doc: Drawing, standard: Standard | None = None) -> Drawn:
    """The points of a drawing somebody returned, whatever program it went through."""
    standard = standard or ELECTRICS
    section = standard.code
    numbered = re.compile(rf"^{re.escape(section)}_(\d+)(?: .*)?$")
    signs = {f"{section}_{name}" for _, name in standard.signs.values()}
    found: dict[int, list[tuple[int, int]]] = {}
    added: list[tuple[str, int, int]] = []
    for ref in doc.modelspace().query("INSERT"):
        at = (round(ref.dxf.insert.x), round(ref.dxf.insert.y))
        m = numbered.match(ref.dxf.name)
        if m:
            found.setdefault(int(m.group(1)), []).append(at)
        elif ref.dxf.name in signs:
            added.append((ref.dxf.name, at[0], at[1]))
    return Drawn(
        points={n: places[0] for n, places in found.items() if len(places) == 1},
        repeated={n: places for n, places in found.items() if len(places) > 1},
        added=added,
    )


def points_xlsx(
    rows: list[Row],
    catalog: dict[str, dict[str, Any]],
    lines: dict[str, str],
    base_version: str = "",
    standard: Standard | None = None,
) -> bytes:
    """The table for a person: names in place of keys, lists to choose from, how to fill it."""
    standard = standard or ELECTRICS
    wb = Workbook()
    wb.remove(wb.worksheets[0])
    ws = wb.create_sheet("Точки")
    head = [
        "№",
        "Помещение",
        "Прибор",
        "Где",
        "Вдоль стены, мм",
        "От северной стены, мм",
        "Высота от пола, мм",
        standard.line_title,
        "Клавиша",
        "Длина, мм",
        "Поворот",
        "X, мм",
        "Y, мм",
        "Примечание",
    ]
    ws.append(head)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    devices = sorted(
        (str(v.get("name", k)) for k, v in catalog.items() if v.get("kind") in standard.signs),
    )
    for r in sorted(rows, key=lambda r: r.number):
        ws.append(
            [
                r.number,
                r.room,
                str(catalog.get(r.key, {}).get("name", r.key)),
                r.place,
                r.along,
                r.across or None,
                r.height or None,
                lines.get(r.line, r.line),
                r.control or None,
                r.length or None,
                r.turn or None,
                r.x,
                r.y,
                r.note or None,
            ]
        )
    ws.freeze_panes = "B2"
    widths = (6, 22, 40, 10, 12, 14, 12, 34, 14, 10, 9, 9, 9, 44)
    for letter, width in zip("ABCDEFGHIJKLMN", widths, strict=True):
        ws.column_dimensions[letter].width = width

    cat = wb.create_sheet("Каталог")
    cat.append(["Прибор", "Ключ"])
    for name in devices:
        key = next(k for k, v in catalog.items() if str(v.get("name", k)) == name)
        cat.append([name, key])
    cat.column_dimensions["A"].width = 52
    cat.column_dimensions["B"].width = 18
    ln = wb.create_sheet("Линии")
    ln.append([standard.line_title, "Ключ"])
    for key, name in lines.items():
        ln.append([name, key])
    ln.column_dimensions["A"].width = 44
    ln.column_dimensions["B"].width = 16

    last = max(len(rows) + 200, 400)
    for column, formula in (
        ("C", f"=Каталог!$A$2:$A${len(devices) + 1}"),
        ("D", '"' + ",".join(SIDES) + '"'),
        ("H", f"=Линии!$A$2:$A${len(lines) + 1}" if lines else ""),
    ):
        if not formula:
            continue
        check = DataValidation(type="list", formula1=formula, allow_blank=True)
        ws.add_data_validation(check)
        check.add(f"{column}2:{column}{last}")

    how = wb.create_sheet("Как заполнять")
    for line in (
        "Одна строка — одна точка. Номер точки один и тот же здесь и на чертеже.",
        standard.height_note,
        "«Где»: стена комнаты по сторонам света (север вверху чертежа), потолок или пол.",
        "«Вдоль стены»: от западного угла комнаты для северной и южной стены, "
        "от северного угла для западной и восточной.",
        "На потолке и на полу: «Вдоль стены» — от западной стены, "
        "«От северной стены» — от северной.",
        *standard.how,
        "X и Y — место точки на чертеже. Если передвинули точку на чертеже, "
        "их можно не править: портал возьмёт место с чертежа.",
        "Новая точка: добавьте строку без номера. Номер даст портал.",
        "Убрать точку: удалите строку. Номера остальных не меняйте.",
        "«Прибор» выбирается из списка на листе «Каталог»"
        + (f", «{standard.line_title}» — на листе «Линии»." if lines else "."),
        f"Сделано на основе версии: {base_version}." if base_version else "",
    ):
        if line:
            how.append([line])
    how.column_dimensions["A"].width = 120
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
