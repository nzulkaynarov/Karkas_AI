"""The electrician's sheets from the 3D model: plans with ties, the panel, the points, materials.

A3 landscape, 1:50. Every number comes from ``services/electrical.py``: moving a point in the
editor and asking for the sheets again is the whole way to change them. The light is drawn
by its keys: a letter beside a lamp is the key of its room that turns it on.
"""

from __future__ import annotations

import html
import math
from datetime import datetime
from typing import Any

from karkas_ai.services import electrical, object_library
from karkas_ai.services.electrical import CEILING, OUTSIDE, House, Point

SCALE = 20.0  # mm on paper per metre: 1:50
PAD = 1.0  # m of paper above and below the house: room for the points of the facades
PAD_X = 1.6  # and at its sides
ROWS = 30  # lines of the points table on one sheet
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
h2 { font-size: 10.5pt; margin: 3mm 0 1mm }
.cols { column-count: 2; column-gap: 10mm }
.cols h2 { break-after: avoid }
.cols ul { break-inside: avoid }
"""


def _e(text: object) -> str:
    return html.escape(str(text))


def _symbol(kind: str, count: int, colour: str = INK, key: str = "", side: str = "") -> str:
    """The device's sign, drawn as if its wall were above it (the room is below)."""
    s = f'stroke="{colour}" stroke-width=".35" fill="none"'
    cross = f'<path d="M-.9-.9L.9 .9M-.9 .9L.9-.9" {s}/>'
    if key == "track":
        return _run(7, key, colour)
    if key.startswith("led_strip"):
        return _run(7, key, colour)
    if kind == "light" and side not in {CEILING, ""}:  # on a wall
        return f'<path d="M-1.9 0a1.9 1.9 0 0 0 3.8 0Z" {s} style="fill:#fff"/>'
    if kind == "light" and key.startswith("spot"):
        return f'<circle r="1.4" {s} style="fill:#fff"/>{cross}'
    if kind == "light" and key == "pendant":
        return f'<circle r="2.8" {s} style="fill:#fff"/><circle r=".9" fill="{colour}"/>'
    if kind == "light":
        return f'<circle r="2.4" {s}/><path d="M-1.7-1.7L1.7 1.7M-1.7 1.7L1.7-1.7" {s}/>'
    if kind == "sensor":
        dot = f'<circle r=".5" fill="{colour}"/>'
        return f'<rect x="-1.3" y="-1.3" width="2.6" height="2.6" {s}/>{dot}'
    if kind == "panel":
        return f'<rect x="-3.8" y="0" width="7.6" height="2.4" fill="{colour}"/>'
    if kind == "cabinet":
        return f'<rect x="-3.8" y="0" width="7.6" height="2.4" {s}/>'
    if kind == "outlet" and side == CEILING:
        return f'<path d="M0-1.8L1.8 0L0 1.8L-1.8 0Z" {s}/>'
    if kind == "outlet":
        return f'<path d="M0 0V2.2" {s}/><path d="M-1.4 2.2H1.4L0 4.4Z" fill="{colour}"/>'
    if kind == "switch":
        keys = "".join(f'<path d="M{1.4 + i * 0.9} 4.6l1.2 1" {s}/>' for i in range(count))
        return f'<circle cy="1.4" r="1" {s}/><path d="M.6 2.1L2.9 5" {s}/>{keys}'
    fill = colour if kind == "socket_wet" else "none"
    out = f'<path d="M0 0V1" {s}/><path d="M-2 3a2 2 0 0 1 4 0Z" {s} style="fill:{fill}"/>'
    return out


def _run(length: float, key: str, colour: str = INK) -> str:
    """A track or a strip of this length on paper, drawn along x about its middle."""
    half = length / 2
    if key == "track":
        dots = "".join(
            f'<circle cx="{-half + (i + 0.5) * length / n:.2f}" r=".75" fill="{colour}"/>'
            for n in [max(1, round(length / 10))]
            for i in range(n)
        )
        return f'<path d="M{-half:.2f} 0H{half:.2f}" stroke="{colour}" stroke-width=".7"/>{dots}'
    return (
        f'<path d="M{-half:.2f} 0H{half:.2f}" stroke="{colour}" stroke-width=".55" '
        'stroke-dasharray="1.7 .9"/>'
    )


_PHASES = {1: "одна фаза", 3: "три фазы"}
_TURN = {"север": 0, "восток": 90, "юг": 180, "запад": 270, CEILING: 0}
_ACROSS = {"север": "юг", "юг": "север", "запад": "восток", "восток": "запад", CEILING: CEILING}
_LETTERS = "абвгдежзик"


def _count(p: Point) -> int:
    params = object_library.library().get(p.key, {}).get("params", {})
    return int(params.get("gangs", params.get("keys", 1)))


def _label(x: float, y: float, text: str, size: float, colour: str, bold: bool = False) -> str:
    """A text on a white halo: drawn twice, as the PDF maker does not know `paint-order`."""
    at = f'x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="middle"'
    at += ' font-weight="bold"' if bold else ""
    halo = f'<text {at} fill="#fff" stroke="#fff" stroke-width=".9">{_e(text)}</text>'
    return f'{halo}<text {at} fill="{colour}">{_e(text)}</text>' if text else ""


def _plan(house: House, shown: list[Point], tags: dict[str, str]) -> str:
    xs = [v for w in house.walls for v in (w["start"][0], w["end"][0])]
    zs = [v for w in house.walls for v in (w["start"][1], w["end"][1])]
    x0, z0 = min(xs) - PAD_X, min(zs) - PAD
    width, height = (max(xs) + PAD_X - x0) * SCALE, (max(zs) + PAD - z0) * SCALE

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
    taken: list[tuple[float, float, float]] = []
    marks: list[str] = []
    signs = [(*at(p.x, p.z), p.node_id) for p in shown]
    for p in shown:
        px, py = at(p.x, p.z)
        # On a facade the wall is on the other side of the device.
        side = _ACROSS[p.side] if p.room == OUTSIDE else p.side
        if p.length:
            # A strip on a wall is drawn a little off it, to be seen.
            off = -1.3 if p.side != CEILING else 0.0
            turn = p.turn if p.side == CEILING else _TURN[side]
            marks.append(
                f'<g transform="translate({px:.2f} {py:.2f}) rotate({turn}) translate(0 {-off})">'
                f"{_run(p.length / 1000 * SCALE, p.key)}</g>"
            )
        else:
            marks.append(
                f'<g transform="translate({px:.2f} {py:.2f}) rotate({_TURN[side]})">'
                f"{_symbol(p.kind, _count(p), key=p.key, side=p.side)}</g>"
            )
        small = [f"×{_count(p)}"] if p.kind in {"socket", "socket_wet"} and _count(p) > 1 else []
        small += [f"h{p.height}"] if p.side != CEILING else []
        small += [f"{p.length / 1000:.1f} м".replace(".", ",")] if p.length else []
        small += [tags[p.node_id]] if tags.get(p.node_id) else []
        text = " ".join(small)
        half = max(len(str(p.number)) * 1.0, len(text) * 0.62) + 0.6
        dx, dy = {
            "север": (0, 9.5),
            "юг": (0, -8.6),
            "запад": (4.5 + half, 1),
            "восток": (-4.5 - half, 1),
            CEILING: (4.2, -1.2),
        }[side]
        lx, ly = px + dx, py + dy
        # Two devices one above another: their numbers step aside, not over each other
        # and not over the sign of a neighbour.
        while any(abs(lx - a) < half + h and abs(ly - b) < 5 for a, b, h in taken) or any(
            abs(lx - a) < half + 1.8 and abs(ly + 0.4 - b) < 4.2
            for a, b, i in signs
            if i != p.node_id or not i
        ):
            ly += -5.4 if side == "юг" else 5.4
        taken.append((lx, ly, half))
        marks.append(_label(lx, ly, str(p.number), 2.9, "#0f4c81", bold=True))
        marks.append(_label(lx, ly + 2.6, text, 2.1, "#3f3d38"))
    for name in house.zones:
        west, east, north, south = house.rects[name]
        cx, cy = at((west + east) / 2, (north + south) / 2)
        size = f"{round((east - west) * 1000)}×{round((south - north) * 1000)}"
        half, room = max(len(name) * 1.0, len(size) * 0.8), (south - north) * SCALE / 2
        wide = (east - west) * SCALE / 2 - half
        busy = [(a, b) for a, b, _ in taken] + [at(p.x, p.z) for p in shown]
        # along a track or a strip too, not only at its middle
        busy += [
            at(p.x + (0 if p.turn else k / 5), p.z + (k / 5 if p.turn else 0))
            for p in shown
            if p.length and p.side == CEILING
            for k in range(-p.length // 400, p.length // 400 + 1)
        ]

        def clash(
            d: tuple[float, float],
            cx: float = cx,
            cy: float = cy,
            half: float = half,
            busy: list[tuple[float, float]] = busy,
        ) -> int:
            return sum(
                abs(cx + d[0] - a) < half + 5 and -5 < cy + d[1] + 8 - b < 8 for a, b in busy
            )

        # The name keeps to the middle of the room unless a point's number is there.
        steps = [
            (float(dx), float(dy))
            for dy in range(-48, 49, 4)
            for dx in range(-24, 25, 4)
            if -room - 3 < dy < room - 12 and abs(dx) <= max(0.0, wide)
        ]
        dx, dy = min(steps or [(0.0, 0.0)], key=lambda d: (clash(d), abs(d[1]) + abs(d[0])))
        out.append(
            f'<text x="{cx + dx:.1f}" y="{cy + dy + 7:.1f}" font-size="3.2" text-anchor="middle" '
            f'fill="#55524b">{_e(name)}</text><text x="{cx + dx:.1f}" y="{cy + dy + 10.6:.1f}" '
            f'font-size="2.5" text-anchor="middle" fill="#77736a">{size}</text>'
        )
    out += marks
    out.append("</svg>")
    return "".join(out)


def _legend(kinds: list[tuple[str, int, str, str, str]]) -> str:
    cells = "".join(
        f'<svg width="9mm" height="8mm" viewBox="-4.5 -3 9 9">{_symbol(k, n, key=key, side=side)}'
        f"</svg>{_e(t)}"
        for k, n, key, side, t in kinds
    )
    return f'<div class="legend">{cells}</div>'


def _place(p: Point) -> str:
    if p.side == CEILING and p.length:
        way = "с севера на юг" if p.turn == 90 else "с запада на восток"
        return (
            f"потолок: середина {p.along} от западной стены, {p.across} от северной; "
            f"длина {p.length}, идёт {way}"
        )
    if p.side == CEILING:
        return f"потолок: {p.along} от западной стены, {p.across} от северной"
    corner = "северного" if p.side in {"запад", "восток"} else "западного"
    long = f"; середина, длина {p.length}" if p.length else ""
    if p.room == OUTSIDE:
        wall = {"север": "северный", "юг": "южный", "запад": "западный", "восток": "восточный"}
        return f"{wall[p.side]} фасад, {p.along} от {corner} угла дома{long}"
    wall = {"север": "северная", "юг": "южная", "запад": "западная", "восток": "восточная"}
    return f"{wall[p.side]} стена, {p.along} от {corner} угла{long}"


def _name(p: Point) -> str:
    item = object_library.library().get(p.key)
    return str(item["name"]) if item else "Светильник потолочный"


def _letters(points: list[Point]) -> dict[tuple[str, str], str]:
    """A letter for every key of a room: in the order of its fullest switches, then the
    keys no switch has (a lamp with a switch of its own)."""
    lit = {(p.room, p.switch) for p in points if p.switch and p.kind != "switch"}
    wanted: list[tuple[str, str]] = []
    frames = [electrical.controls(p) for p in points if p.kind == "switch"]
    for room, keys in sorted(frames, key=lambda f: -len(f[1])):
        wanted += [(room, k) for k in keys]
    wanted += [(p.room, p.switch) for p in points if p.kind != "switch"]
    out: dict[tuple[str, str], str] = {}
    seen: dict[str, int] = {}
    for room, key in wanted:
        if (room, key) in lit and (room, key) not in out:
            out[(room, key)] = _LETTERS[seen.get(room, 0) % len(_LETTERS)]
            seen[room] = seen.get(room, 0) + 1
    return out


def _sheets_of(rows: list[tuple[str, int]]) -> list[list[str]]:
    """Rows of a table by the sheet: a long row takes two lines of the sheet's ROWS."""
    out: list[list[str]] = [[]]
    used = 0
    for row, lines in rows:
        if used + lines > ROWS and out[-1]:
            out.append([])
            used = 0
        out[-1].append(row)
        used += lines
    return out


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
    light = [p for p in all_points if p.kind in {"light", "switch", "sensor"} or p.switch]
    power = [p for p in all_points if p not in light]
    letters = _letters(all_points)
    tags: dict[str, str] = {}
    for p in light:
        if p.kind == "switch":
            lit, keys = electrical.controls(p)
            tags[p.node_id] = ",".join(letters.get((lit, k), k) for k in keys)
        elif p.switch:
            tags[p.node_id] = letters[(p.room, p.switch)]

    def purpose(p: Point) -> str:
        key = f"клавиша «{p.switch}» ({letters[(p.room, p.switch)]})" if p.switch else ""
        return ", ".join(x for x in (p.note, key) if x)

    rows = [
        (
            f'<tr><td class="n">{p.number}</td><td>{_e(p.room)}</td><td>{_e(_name(p))}</td>'
            f"<td>{_e(_place(p))}</td>"
            f'<td class="n">{p.height if p.side != CEILING else "—"}</td>'
            f"<td>{group_name.get(p.group, '') if p.kind not in boxes else ''}</td>"
            f"<td>{_e(purpose(p))}</td></tr>",
            2 if max(len(_place(p)), len(_name(p)), len(purpose(p))) > 48 else 1,
        )
        for p in all_points
    ]
    # As many rows as one A3 sheet holds; the rest goes on with its own title.
    parts = _sheets_of(rows)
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
        + (f" — {_e(inp['total_note'])}" if inp.get("total_note") else "")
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
    notes = (
        electrical.remarks(scene)
        + [f"Нет в модели: {x}." for x in checks.get("not_in_model", [])]
        + [f"На месте: {x}" for x in checks.get("on_site", [])]
    )
    look = (
        "<h1>Что проверить</h1><ul>" + "".join(f"<li>{_e(x)}</li>" for x in notes) + "</ul>"
        if notes
        else ""
    )
    own = set((r.get("light") or {}).get("own_switch", []))
    key_rows = ""
    order = [*house.zones, OUTSIDE]
    for room, key, lamps, switches in sorted(
        electrical.light_keys(scene), key=lambda k: (order.index(k[0]), letters[(k[0], k[1])])
    ):
        kinds: dict[str, list[int]] = {}
        for p in lamps:
            # A bare cable end is named by what it is for.
            what = p.note.split(":")[0] if p.key == "cable_outlet" and p.note else _name(p)
            kinds.setdefault(what, []).append(p.length)
        lit = "; ".join(
            f"{k} — {len(v)}" + (f" шт, {sum(v) / 1000:.1f} м".replace(".", ",") if sum(v) else "")
            for k, v in kinds.items()
        )
        lm = sum(electrical.output(p)[0] for p in lamps)
        watts = sum(electrical.output(p)[1] for p in lamps)
        eye = any(p.kind == "sensor" for p in lamps)
        where = (
            "датчик движения"
            if eye
            else ", ".join(
                f"№ {p.number}" + (f" ({p.room})" if p.room != room else "") for p in switches
            )
            or ("выключатель на приборе" if key in own else "нет клавиши")
        )
        if room == OUTSIDE and any("датчик" in _name(p) for p in lamps):
            where += ", датчик движения на приборе"
        key_rows += (
            f"<tr><td>{_e(room)}</td><td>{letters[(room, key)]}</td><td>{_e(key)}</td>"
            f"<td>{_e(lit)}</td>"
            f'<td class="n">{lm or "—"}</td><td class="n">{watts or "—"}</td>'
            f"<td>{_e(where)}</td></tr>"
        )
    low = "".join(
        f'<tr><td class="n">{p.number}</td><td>{_e(p.room)}</td><td>{_e(_name(p))}</td>'
        f"<td>{_e(_place(p))}</td><td>{_e(p.note)}</td></tr>"
        for p in all_points
        if p.group == "low"
    )
    smart = "".join(
        f"<h2>{_e(part['title'])}</h2><ul>"
        + "".join(f"<li>{_e(x)}</li>" for x in part["items"])
        + "</ul>"
        for part in r.get("smart", [])
    )
    body = [
        sheet(
            1,
            "План розеток, выводов и щитов, 1:50",
            _plan(house, power, {})
            + _legend(
                [
                    ("socket", 1, "", "", "розетка: ×2 — мест, h — низ от пола, мм"),
                    ("socket_wet", 1, "", "", "влагозащищённая"),
                    ("outlet", 1, "", "", "вывод кабеля"),
                    ("outlet", 1, "", CEILING, "точка на потолке"),
                    ("panel", 1, "", "", "щит дома"),
                    ("cabinet", 1, "", "", "основной щит участка, слаботочный щит"),
                ]
            ),
            " · номер — строка в таблице ЭО-3",
        ),
        sheet(
            2,
            "План света и выключателей, 1:50",
            _plan(house, light, tags)
            + _legend(
                [
                    ("light", 1, "track", CEILING, "трек"),
                    ("light", 1, "led_strip", CEILING, "лента"),
                    ("light", 1, "spot", CEILING, "точечный"),
                    ("light", 1, "pendant", CEILING, "люстра-подвес"),
                    ("light", 1, "", CEILING, "накладной"),
                    ("light", 1, "", "север", "бра, уличный"),
                    ("sensor", 1, "", CEILING, "датчик движения"),
                    ("outlet", 1, "", "", "вывод: зеркало, вентилятор"),
                    ("switch", 1, "", "", "выключатель, чёрточки — клавиши"),
                ]
            ),
            " · буква — клавиша комнаты, которая включает прибор; у выключателя — его клавиши "
            "по порядку (таблица ЭО-6)",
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
    if key_rows:
        body.append(
            sheet(
                6,
                "Свет: группы и клавиши",
                "<table><tr><th>Помещение</th><th>Буква</th><th>Клавиша</th><th>Что включает</th>"
                "<th>Свет, лм</th><th>Мощность, Вт</th><th>Где включается</th></tr>"
                f"{key_rows}</table>"
                + "".join(f"<p>{_e(x)}</p>" for x in (r.get("light") or {}).get("notes", [])),
            )
        )
    if smart or low:
        body.append(
            sheet(
                7,
                "Умный дом, слаботочка, робот-пылесос: что заложить до отделки",
                f'<div class="cols">{smart}</div>'
                + (
                    "<h2>Слаботочные точки</h2><table><tr><th>№</th><th>Помещение</th>"
                    f"<th>Точка</th><th>Место, мм</th><th>Для чего</th></tr>{low}</table>"
                    if low
                    else ""
                ),
            )
        )
    return f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>{"".join(body)}'


def sheets_pdf(scene: dict[str, Any], title: str, version: int | None = None) -> bytes:
    from weasyprint import HTML

    return bytes(HTML(string=sheets_html(scene, title, version)).write_pdf())
