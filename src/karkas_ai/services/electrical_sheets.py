"""The electrician's sheets from the 3D model: plans with ties, the panel, the points, materials.

A3 landscape, 1:50. Every number comes from ``services/electrical.py``: moving a point in the
editor and asking for the sheets again is the whole way to change them.
"""

from __future__ import annotations

import html
import math
from datetime import datetime
from typing import Any

from karkas_ai.services import electrical, object_library
from karkas_ai.services.electrical import House, Point

SCALE = 20.0  # mm on paper per metre: 1:50
PAD = 1.0  # m of paper round the house
ROWS = 40  # rows of the points table on one sheet
INK, WARN = "#1b1a17", "#9a5b00"
WALL, GLASS = "#c9c6bf", "#7fa8c9"

CSS = """
@page { size: A3 landscape; margin: 10mm }
body { font: 9pt "DejaVu Sans", sans-serif; color: #1b1a17; margin: 0 }
section { page-break-after: always; position: relative }
section:last-child { page-break-after: auto }
h1 { font-size: 14pt; margin: 0 0 1mm }
.sub { color: #55524b; margin: 0 0 3mm }
table { border-collapse: collapse; width: 100% }
td, th { border: .2mm solid #b8b4ab; padding: 1mm 1.6mm; text-align: left; vertical-align: top }
th { background: #f0eee9 }
.n { text-align: right; white-space: nowrap }
.draft { position: absolute; right: 0; top: 0; color: #b3261e; border: .4mm solid #b3261e;
  padding: 1mm 3mm; font-weight: bold }
.warn { color: #9a5b00 }
.legend { margin-top: 2mm }
ul { margin: 0 0 3mm; padding-left: 5mm }
table + h1, p + h1, ul + h1 { margin-top: 4mm }
.legend svg { vertical-align: middle; margin: 0 1mm 0 4mm }
"""


def _e(text: object) -> str:
    return html.escape(str(text))


def _symbol(kind: str, count: int, colour: str = INK) -> str:
    """The device's sign, drawn as if its wall were above it (the room is below)."""
    s = f'stroke="{colour}" stroke-width=".35" fill="none"'
    if kind == "light":
        return f'<circle r="2.4" {s}/><path d="M-1.7-1.7L1.7 1.7M-1.7 1.7L1.7-1.7" {s}/>'
    if kind == "panel":
        return f'<rect x="-3.8" y="0" width="7.6" height="2.4" fill="{colour}"/>'
    if kind == "cabinet":
        return f'<rect x="-3.8" y="0" width="7.6" height="2.4" {s}/>'
    if kind == "outlet":
        return f'<path d="M0 0V2.2" {s}/><path d="M-1.4 2.2H1.4L0 4.4Z" fill="{colour}"/>'
    if kind == "switch":
        keys = "".join(f'<path d="M{1.4 + i * 0.9} 4.6l1.2 1" {s}/>' for i in range(count))
        return f'<circle cy="1.4" r="1" {s}/><path d="M.6 2.1L2.9 5" {s}/>{keys}'
    fill = colour if kind == "socket_wet" else "none"
    out = f'<path d="M0 0V1" {s}/><path d="M-2 3a2 2 0 0 1 4 0Z" {s} style="fill:{fill}"/>'
    return out


_PHASES = {1: "одна фаза", 3: "три фазы"}
_TURN = {"север": 0, "восток": 90, "юг": 180, "запад": 270, "потолок": 0}


def _count(p: Point) -> int:
    params = object_library.library().get(p.key, {}).get("params", {})
    return int(params.get("gangs", params.get("keys", 1)))


def _label(x: float, y: float, text: str, size: float, colour: str, bold: bool = False) -> str:
    """A text on a white halo: drawn twice, as the PDF maker does not know `paint-order`."""
    at = f'x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="middle"'
    at += ' font-weight="bold"' if bold else ""
    halo = f'<text {at} fill="#fff" stroke="#fff" stroke-width=".9">{_e(text)}</text>'
    return f'{halo}<text {at} fill="{colour}">{_e(text)}</text>' if text else ""


def _plan(house: House, shown: list[Point], links: list[tuple[Point, Point]]) -> str:
    xs = [v for w in house.walls for v in (w["start"][0], w["end"][0])]
    zs = [v for w in house.walls for v in (w["start"][1], w["end"][1])]
    x0, z0 = min(xs) - PAD, min(zs) - PAD
    width, height = (max(xs) + PAD - x0) * SCALE, (max(zs) + PAD - z0) * SCALE

    def at(x: float, z: float) -> tuple[float, float]:
        return (x - x0) * SCALE, (z - z0) * SCALE

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.1f}mm" height="{height:.1f}mm" '
        f'viewBox="0 0 {width:.2f} {height:.2f}" font-family="DejaVu Sans">'
    ]
    for w in house.walls:
        (ax, ay), (bx, by) = at(*w["start"]), at(*w["end"])
        t = float(w.get("thickness") or 0.1) * SCALE
        out.append(
            f'<line x1="{ax:.2f}" y1="{ay:.2f}" x2="{bx:.2f}" y2="{by:.2f}" stroke="{WALL}" '
            f'stroke-width="{t:.2f}" stroke-linecap="square"/>'
        )
    for w in house.walls:
        (sx, sz), (ex, ez) = w["start"], w["end"]
        length = math.dist((sx, sz), (ex, ez)) or 1.0
        for o in house.openings(w["id"]):
            a, b = ((o["position"][0] + k * o["width"] / 2) / length for k in (-1, 1))
            (ax, ay), (bx, by) = (at(sx + (ex - sx) * v, sz + (ez - sz) * v) for v in (a, b))
            t = float(w.get("thickness") or 0.1) * SCALE + 0.2
            colour = "#ffffff" if o["type"] == "door" else "#eaf2f8"
            out.append(
                f'<line x1="{ax:.2f}" y1="{ay:.2f}" x2="{bx:.2f}" y2="{by:.2f}" '
                f'stroke="{colour}" stroke-width="{t:.2f}"/>'
            )
            if o["type"] == "window":
                out.append(
                    f'<line x1="{ax:.2f}" y1="{ay:.2f}" x2="{bx:.2f}" y2="{by:.2f}" '
                    f'stroke="{GLASS}" stroke-width=".5"/>'
                )
    taken: list[tuple[float, float]] = []
    marks: list[str] = []
    for p in shown:
        px, py = at(p.x, p.z)
        marks.append(
            f'<g transform="translate({px:.2f} {py:.2f}) rotate({_TURN[p.side]})">'
            f"{_symbol(p.kind, _count(p))}</g>"
        )
        dx, dy = {
            "север": (0, 9.5),
            "юг": (0, -8.6),
            "запад": (8.5, 1),
            "восток": (-8.5, 1),
            "потолок": (4.6, -2),
        }[p.side]
        lx, ly = px + dx, py + dy
        # Two devices one above another: their numbers step aside, not over each other.
        while any(abs(lx - a) < 8 and abs(ly - b) < 5 for a, b in taken):
            if p.side in {"запад", "восток"}:
                lx += 9 if p.side == "запад" else -9
            else:
                ly += 5.4 if p.side == "север" else -5.4
        taken.append((lx, ly))
        small = [f"×{_count(p)}"] if p.kind in {"socket", "socket_wet"} and _count(p) > 1 else []
        small += [f"h{p.height}"] if p.kind != "light" else []
        marks.append(_label(lx, ly, str(p.number), 2.9, "#0f4c81", bold=True))
        marks.append(_label(lx, ly + 2.6, " ".join(small), 2.1, "#3f3d38"))
    for name in house.zones:
        west, east, north, south = house.rects[name]
        cx, cy = at((west + east) / 2, (north + south) / 2)
        size = f"{round((east - west) * 1000)}×{round((south - north) * 1000)}"
        half, room = max(len(name) * 1.0, len(size) * 0.8), (south - north) * SCALE / 2

        def clash(dy: float, cx: float = cx, cy: float = cy, half: float = half) -> int:
            return sum(
                abs(cx - a) < half + 6 and -6 < cy + dy + 8 - b < 9
                for a, b in taken + [at(p.x, p.z) for p in shown]
            )

        # The name keeps to the middle of the room unless a point's number is there.
        steps = [d for d in (0, -12, 12, -24, 24, -36, 36, -48, 48) if -room - 3 < d < room - 12]
        dy = min(steps or [0], key=lambda d: (clash(d), abs(d)))
        out.append(
            f'<text x="{cx:.1f}" y="{cy + dy + 7:.1f}" font-size="3.2" text-anchor="middle" '
            f'fill="#55524b">{_e(name)}</text><text x="{cx:.1f}" y="{cy + dy + 10.6:.1f}" '
            f'font-size="2.5" text-anchor="middle" fill="#77736a">{size}</text>'
        )
    for a_point, b_point in links:
        (ax, ay), (bx, by) = at(a_point.x, a_point.z), at(b_point.x, b_point.z)
        out.append(
            f'<path d="M{ax:.1f} {ay:.1f}Q{(ax + bx) / 2 + 4:.1f} {(ay + by) / 2 - 4:.1f} '
            f'{bx:.1f} {by:.1f}" stroke="#9aa4ae" stroke-width=".25" stroke-dasharray="1.2 .9" '
            f'fill="none"/>'
        )
    out += marks
    out.append("</svg>")
    return "".join(out)


def _legend(kinds: list[tuple[str, int, str]]) -> str:
    cells = "".join(
        f'<svg width="9mm" height="8mm" viewBox="-4.5 -1.5 9 8">{_symbol(k, n)}</svg>{_e(t)}'
        for k, n, t in kinds
    )
    return f'<div class="legend">{cells}</div>'


def _place(p: Point) -> str:
    if p.kind == "light":
        return f"от западной стены {p.along}, {p.note}"
    corner = "северного" if p.side in {"запад", "восток"} else "западного"
    wall = {"север": "северная", "юг": "южная", "запад": "западная", "восток": "восточная"}[p.side]
    return f"{wall} стена, {p.along} от {corner} угла"


def _name(p: Point) -> str:
    if p.kind == "light":
        return "Светильник потолочный"
    return str(object_library.library()[p.key]["name"])


def sheets_html(scene: dict[str, Any], title: str, version: int | None) -> str:
    house = House(scene)
    all_points = electrical.points(scene)
    lines = electrical.groups(scene)
    made = datetime.now().strftime("%d.%m.%Y %H:%M")
    foot = f"{title} · из 3D-модели" + (f", версия {version}" if version else "") + f" · {made}"
    group_name = {g.key: f"Гр. {i}" for i, g in enumerate(lines, 1)}

    def sheet(n: int, name: str, body: str, sub: str = "") -> str:
        return (
            f'<section><div class="draft">ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА</div>'
            f'<h1>ЭО-{n}. {_e(name)}</h1><p class="sub">{_e(foot)}{sub}</p>{body}</section>'
        )

    boxes = electrical.BOXES
    power = [p for p in all_points if p.kind in {"socket", "socket_wet", "outlet"} | boxes]
    light = [p for p in all_points if p.kind in {"light", "switch"}]
    lamps = [p for p in light if p.kind == "light"]
    links = [
        (s, lamp)
        for s in light
        if s.kind == "switch"
        for lamp in lamps
        if s.note == f"Свет: {lamp.room}"
    ]
    rows = [
        f'<tr><td class="n">{p.number}</td><td>{_e(p.room)}</td><td>{_e(_name(p))}</td>'
        f"<td>{_e(_place(p))}</td>"
        f'<td class="n">{p.height if p.kind != "light" else "потолок"}</td>'
        f"<td>{group_name.get(p.group, '') if p.kind not in boxes else ''}</td>"
        f"<td>{_e(p.note) if p.kind != 'light' else ''}</td></tr>"
        for p in all_points
    ]
    # As many rows as one A3 sheet holds; the rest goes on with its own title.
    parts = [rows[i : i + ROWS] for i in range(0, len(rows), ROWS)] or [[]]
    r = electrical.rules()
    inp = r.get("input") or {}
    many = int(inp.get("phases", 3)) > 1
    panel = "".join(
        f"<tr><td>Гр. {i}</td><td>{_e(g.name)}"
        + ('<div class="warn">Проверяет инженер</div>' if g.red_zone else "")
        + f'</td><td class="n">{len(g.points)}</td><td class="n">{g.watts or "—"}</td>'
        + (f"<td>{g.phase}</td>" if many else "")
        + f"<td>{_e(g.breaker)}</td><td>{_e(g.rcd)}</td><td>{_e(g.cable)}</td>"
        f'<td class="n">{g.cable_m}</td></tr>'
        for i, g in enumerate(lines, 1)
    )
    total = sum(g.watts for g in lines)
    names = sorted({g.phase for g in lines if g.watts})
    load = (
        "По фазам, Вт: "
        + ", ".join(f"{k} {sum(g.watts for g in lines if g.phase == k)}" for k in names)
        if many
        else f"Всего по линиям: {total} Вт"
    )
    buy = "".join(
        f'<tr><td>{_e(name)}</td><td>{unit}</td><td class="n">{n:g}</td></tr>'
        for name, unit, n in electrical.materials(scene)
    )
    feed, checks = "", r.get("checks") or {}
    if inp:
        volts = int(inp.get("volts", 230))
        carry = ", ".join(f"{a} А — {a * volts} Вт" for a in inp.get("breakers_a", []))
        metres = electrical.feeder_m(scene)
        feed = (
            f"<p>Ввод: {_PHASES.get(inp['phases'], inp['phases'])}"
            + (f", автомат {_e(inp['breaker'])}" if inp.get("breaker") else "")
            + (f", кабель {_e(inp['cable'])}" if inp.get("cable") else "")
            + f" — {_e(inp['note'])}; в ведомость не входит."
            + (f" Автомат ввода пропускает: {carry}." if carry and not many else "")
            + (f" От основного щита участка до щита дома {metres} м кабеля." if metres else "")
            + (f" У ввода оставить: {_e('; '.join(inp['reserve']))}." if inp.get("reserve") else "")
            + "</p>"
        )
    notes = electrical.remarks(scene) + [
        f"Нет в модели: {x}." for x in checks.get("not_in_model", [])
    ]
    look = (
        "<h1>Что проверить</h1><ul>" + "".join(f"<li>{_e(x)}</li>" for x in notes) + "</ul>"
        if notes
        else ""
    )
    body = [
        sheet(
            1,
            "План розеток и выводов, 1:50",
            _plan(house, power, [])
            + _legend(
                [
                    ("socket", 1, "розетка: ×2 — мест, h — низ от пола, мм"),
                    ("socket_wet", 1, "влагозащищённая"),
                    ("outlet", 1, "вывод кабеля"),
                    ("panel", 1, "щит дома"),
                    ("cabinet", 1, "основной щит участка, слаботочный щит"),
                ]
            ),
            " · номер — строка в таблице ЭО-3",
        ),
        sheet(
            2,
            "План света и выключателей, 1:50",
            _plan(house, light, links)
            + _legend(
                [
                    ("light", 1, "светильник"),
                    ("switch", 1, "выключатель, чёрточки — клавиши"),
                ]
            ),
        ),
        *(
            sheet(
                3,
                "Привязки точек" + (f", лист {k} из {len(parts)}" if len(parts) > 1 else ""),
                "<table><tr><th>№</th><th>Помещение</th><th>Прибор</th><th>Место, мм</th>"
                "<th>Низ от пола, мм</th><th>Группа</th><th>Для чего</th></tr>"
                + "".join(part)
                + "</table>",
            )
            for k, part in enumerate(parts, 1)
        ),
        sheet(
            4,
            "Щит",
            "<table><tr><th>Группа</th><th>Что питает</th><th>Точек</th><th>Мощность, Вт</th>"
            + ("<th>Фаза</th>" if many else "")
            + "<th>Автомат</th><th>Защита</th><th>Кабель</th><th>Кабель, м</th></tr>"
            f"{panel}</table><p>{load}. Кабель — по потолку и вниз к точкам, запас 15 %.</p>"
            + feed
            + '<p class="warn">Мощности, сечения и защита типовые. Перед монтажом их, заземление '
            "и щит проверяет инженер-электрик.</p>" + look,
        ),
        sheet(
            5,
            "Ведомость материалов",
            f"<table><tr><th>Материал</th><th>Ед.</th><th>Кол-во</th></tr>{buy}</table>",
        ),
    ]
    return f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>{"".join(body)}'


def sheets_pdf(scene: dict[str, Any], title: str, version: int | None = None) -> bytes:
    from weasyprint import HTML

    return bytes(HTML(string=sheets_html(scene, title, version)).write_pdf())
