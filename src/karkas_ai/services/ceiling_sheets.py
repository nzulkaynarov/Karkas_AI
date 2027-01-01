"""The ceiling sheets: the plan of the house by types and levels, every room with its lights.

A3 landscape. One sheet serves the three crews that meet on a ceiling: the level and the
niches for the one that builds it, every light of the electrical table with its pair of
distances (from the west and from the north wall) for the electrician, the hatches. Every
number comes from ``services/ceilings.py``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from karkas_ai.services import ceilings
from karkas_ai.services.ceilings import Ceiling, Ceilings
from karkas_ai.services.electrical_sheets import _e, _label
from karkas_ai.services.plumbing_sheets import (
    BAND,
    CSS,
    GLASS,
    WALL,
    _edges,
    _house,
    _n,
    _svg,
    plan_scale,
)
from karkas_ai.services.plumbing_sheets import _table as table
from karkas_ai.services.section_files import Row

INK, WARM, NICHE = "#1b1a17", "#9a5b00", "#e7d9b8"
SCALES = (20, 25, 40, 50)
ROOM_MM = 200.0
_IN = {"север": (0, 1), "юг": (0, -1), "запад": (1, 0), "восток": (-1, 0)}


def _light(p: Row, x: float, y: float, k: float) -> str:
    """A light on the ceiling: a line of its length, or a dot."""
    if p.length:
        half = p.length * k / 2
        ax, ay = (0, half) if p.turn == 90 else (half, 0)
        dash = ' stroke-dasharray="1.4 .8"' if "strip" in p.key else ""
        return (
            f'<path d="M{x - ax:.2f} {y - ay:.2f}L{x + ax:.2f} {y + ay:.2f}" stroke="{WARM}" '
            f'stroke-width=".9"{dash}/>'
        )
    return (
        f'<circle cx="{x:.2f}" cy="{y:.2f}" r="1.1" fill="none" stroke="{WARM}" stroke-width=".5"/>'  # noqa: E501
    )


def _marks(row: Ceiling, k: float, dx: float = 0, dy: float = 0) -> str:
    """Hatches as squares, grilles as crossed squares; 400 mm a side on paper."""
    out, half = [], 200 * k
    for places, crossed in ((row.hatches, False), (row.grilles, True)):
        for along, across in places:
            x, y = dx + along * k, dy + across * k
            out.append(
                f'<rect x="{x - half:.2f}" y="{y - half:.2f}" width="{2 * half:.2f}" '
                f'height="{2 * half:.2f}" fill="#ffffff" stroke="{INK}" stroke-width=".35"/>'
            )
            if crossed:
                out.append(
                    f'<path d="M{x - half:.2f} {y - half:.2f}L{x + half:.2f} {y + half:.2f}'
                    f'M{x - half:.2f} {y + half:.2f}L{x + half:.2f} {y - half:.2f}" '
                    f'stroke="{INK}" stroke-width=".25"/>'
                )
    return "".join(out)


def _niches(row: Ceiling, w: float, h: float, k: float) -> str:
    """The curtain niches of a room as bands along their walls; the room's corner is 0, 0."""
    d = row.niche * k
    box = {
        "север": (0.0, 0.0, w, d), "юг": (0.0, h - d, w, d),
        "запад": (0.0, 0.0, d, h), "восток": (w - d, 0.0, d, h),
    }  # fmt: skip
    return "".join(
        '<rect x="{:.2f}" y="{:.2f}" width="{:.2f}" height="{:.2f}" '.format(*box[side])
        + f'fill="{NICHE}"/>'
        for side in row.cornice
    )


def _plan(c: Ceilings) -> str:
    k = 0.02
    walls, at, wide, high = _house(c.plan, k)
    out = [walls]
    for row in c.rows:
        room = c.room(row.room)
        (ax, ay), (bx, by) = at(room["rect"][0], room["rect"][3]), at(*room["rect"][2:0:-1])
        hangs = ceilings.drop(c, row)
        if hangs:
            out.append(
                f'<rect x="{ax:.2f}" y="{ay:.2f}" width="{bx - ax:.2f}" height="{by - ay:.2f}" '
                'fill="#f4efe2"/>'
            )
        bands = _niches(row, bx - ax, by - ay, k)
        out.append(f'<g transform="translate({ax:.2f} {ay:.2f})">{bands}{_marks(row, k)}</g>')
        for p in c.of(row.room):
            px, py = at(p.x, p.y)
            out.append(_light(p, px, py, k))
        x, y = at(*room["label"])
        out.append(_label(x, y, row.room, 2.6, "#55524b"))
        out.append(_label(x, y + 3.6, str(row.level) if hangs else "по плите", 2.6, INK, bold=True))
    return _svg("".join(out), wide, high)


def _room(c: Ceilings, row: Ceiling) -> tuple[str, int]:
    """The room's ceiling seen from above with every light's two distances; the scale it took."""
    room = c.room(row.room)
    x0, y0, x1, y1 = room["rect"]
    scale = next((n for n in SCALES if max(x1 - x0, y1 - y0) / n <= ROOM_MM), SCALES[-1])
    k = 1 / scale
    w, h = (x1 - x0) * k, (y1 - y0) * k
    pad = BAND + 4
    out = [
        f'<g transform="translate({pad} {pad})">'
        f'<path d="M{-BAND} {-BAND}H{w + BAND:.2f}V{h + BAND:.2f}H{-BAND}ZM0 0V{h:.2f}H{w:.2f}V0Z" '
        f'fill="{WALL}"/>',
        _niches(row, w, h, k),
    ]
    for side, a0, a1, kind in _edges(c.plan, room):
        span = (x1 - x0) if side in ("север", "юг") else (y1 - y0)
        a, size = max(a0, 0) * k, (min(a1, span) - max(a0, 0)) * k
        box = {
            "север": (a, -BAND, size, BAND), "юг": (a, h, size, BAND),
            "запад": (-BAND, a, BAND, size), "восток": (w, a, BAND, size),
        }[side]  # fmt: skip
        fill = "#dbe9f4" if kind == "window" else "#ffffff"
        out.append(
            '<rect x="{:.2f}" y="{:.2f}" width="{:.2f}" height="{:.2f}" '.format(*box)
            + f'fill="{fill}" stroke="{GLASS}" stroke-width=".2"/>'
        )
    busy: list[tuple[float, float, float, float]] = []
    lights = c.of(row.room)
    for p in lights:
        x, y, half = p.along * k, p.across * k, p.length * k / 2
        dx, dy = (1.0, half) if p.length and p.turn == 90 else (max(half, 1.6), 1.6)
        busy.append((x - dx, y - dy, x + dx, y + dy))
        out.append(_light(p, x, y, k))
    out.append(_marks(row, k))
    tags = [
        (f"{letter}{n}", along, across)
        for letter, places in (("Л", row.hatches), ("Р", row.grilles))
        for n, (along, across) in enumerate(places, 1)
    ]
    for _, along, across in tags:
        busy.append(
            (along * k - 200 * k, across * k - 200 * k, along * k + 200 * k, across * k + 200 * k)
        )  # noqa: E501
    labels = [
        (f"{p.number}" + (f" · {p.length}" if p.length else ""), p.along, p.across) for p in lights
    ]  # noqa: E501
    for first, along, across in [*labels, *tags]:
        x, y = along * k, across * k
        second = f"→{along} ↓{across}"

        half = max(len(first), len(second)) * 0.33 * 2.5
        spots = [
            (x + sx * a, y + b * 1.4)
            for b in range(-30, 31)
            for sx, a in ((0, 0.0), (1, half + 2), (-1, half + 2))
        ]
        spots.sort(key=lambda s: abs(s[0] - x) + abs(s[1] - y))

        def fault(s: tuple[float, float], half: float = half) -> int:
            box = (s[0] - half, s[1] - 2.7, s[0] + half, s[1] + 2.7)
            outside = box[0] < 0.3 or box[1] < 0.3 or box[2] > w - 0.3 or box[3] > h - 0.3
            return 2 * outside + sum(
                box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in busy
            )

        lx, ly = min(spots, key=fault)
        busy.append((lx - half, ly - 2.7, lx + half, ly + 2.7))
        out.append(_label(lx, ly - 0.4, first, 2.5, WARM, bold=True))
        out.append(_label(lx, ly + 2.3, second, 2.3, INK))
    return _svg("".join(out) + "</g>", w + 2 * pad, h + 2 * pad), scale


def _about(c: Ceilings, row: Ceiling) -> list[str]:
    kind = ceilings.reference()["types"][row.kind]
    hangs = ceilings.drop(c, row)
    out = [
        f"Тип: {kind['name']}.",
        f"Плита — {ceilings.slab(c, row)} мм от чистого пола этого помещения.",
    ]
    if hangs:
        out.append(f"Лицо потолка — {row.level} мм от чистого пола, ниже плиты на {hangs} мм.")
    out.append(f"Площадь потолка {_n(round(ceilings.area_m2(c, row), 1))} м².")
    if row.cornice:
        out.append(
            f"Ниша карниза шириной {row.niche} мм у стены: {', '.join(row.cornice)} "
            f"({_n(round(ceilings.cornice_m(c, row), 1))} м). На плане закрашена."
        )
    for word, letter, places in (("Люк", "Л", row.hatches), ("Решётка", "Р", row.grilles)):
        for n, (along, across) in enumerate(places, 1):
            out.append(f"{word} {letter}{n}: {along} от западной стены, {across} от северной.")
    if row.note:
        out.append(row.note + ".")
    return out


def sheets_html(c: Ceilings, title: str, version: str | int | None) -> str:
    made = datetime.now().strftime("%d.%m.%Y %H:%M")
    foot = (
        f"{title} · по таблице потолков, таблице электрики и обмеру дома"
        + (f", версия {version}" if version else "")
        + f" · {made}"
    )
    count = 0

    def sheet(name: str, body: str, sub: str = "") -> str:
        nonlocal count
        count += 1
        return (
            '<section><div class="draft">ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА</div>'
            f'<h1>ПТ-{count}. {_e(name)}</h1><p class="sub">{_e(foot)}{_e(sub)}</p>{body}</section>'
        )

    types = ceilings.reference()["types"]
    rooms: list[list[Any]] = [
        [
            row.room, types[row.kind]["name"], row.level or "—",
            _n(round(ceilings.area_m2(c, row), 1)), ", ".join(row.cornice) or "—",
            len(row.hatches) or "—",
        ]
        for row in c.rows
    ]  # fmt: skip
    head = ["Помещение", "Тип", "Отметка, мм", "Площадь, м²", "Карниз", "Люки"]
    body = [
        sheet(
            f"План потолков, 1:{plan_scale(c.plan)}",
            f'<div class="side"><div>{_plan(c)}</div><div class="small">'
            + table(head, rooms, {2, 3, 5})
            + "</div></div>",
            " · север вверху; вид сверху, как план пола; закрашено — подвесной потолок, число — "
            "отметка его лица от чистого пола, мм; полоса у стены — ниша карниза; светильники — "
            "из таблицы электрики",
        )
    ]
    for row in c.rows:
        drawing, scale = _room(c, row)
        lights = [
            [
                p.number, ceilings.name_of(p), p.along, p.across, p.length or "—",
                ("с севера на юг" if p.turn == 90 else "с запада на восток") if p.length else "—",
                ceilings.reference()["depth_mm"].get(p.key, 0) or "—", p.note,
            ]
            for p in c.of(row.room)
        ]  # fmt: skip
        cols = ["№", "Прибор", "→ от западной, мм", "↓ от северной, мм", "Длина, мм", "Идёт"]
        body.append(
            sheet(
                f"{row.room}: потолок, 1:{scale}",
                f'<div class="side"><div>{drawing}</div><div><ul>'
                + "".join(f"<li>{_e(x)}</li>" for x in _about(c, row))
                + "</ul>"
                + (
                    table([*cols, "Нужно над потолком, мм", "Примечание"], lights, {0, 2, 3, 4, 6})
                    if lights
                    else "<p>Светильников на потолке нет.</p>"
                )
                + "</div></div>",
                " · север вверху, вид сверху; у светильника: номер по таблице электрики, "
                "→ от западной стены, ↓ от северной; трек и лента — середина и длина; "
                "Л — люк, Р — решётка; всё в мм",
            )
        )
    body.append(
        sheet(
            "Материалы и что проверить",
            '<div class="side"><div>'
            + table(
                ["Наименование", "Ед.", "Кол-во"],
                [[name, unit, _n(n)] for name, unit, n in ceilings.materials(c)],
                {2},
            )
            + "<p>Расход на м² — типовой для одноуровневого каркаса под один слой листа; "
            "сверить с системой, которую выберет бригада.</p></div><div><h2>Проверить</h2><ul>"
            + "".join(f"<li>{_e(x)}</li>" for x in ceilings.remarks(c))
            + "</ul></div></div>",
        )
    )
    return f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>{"".join(body)}'


def sheets_pdf(c: Ceilings, title: str, version: str | int | None = None) -> bytes:
    from weasyprint import HTML

    return bytes(HTML(string=sheets_html(c, title, version)).write_pdf())
